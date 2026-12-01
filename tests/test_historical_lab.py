import copy

import numpy as np
import pandas as pd
import pytest

from bubble_bot.contracts import digest
from bubble_bot.historical_lab import availability_day, flags_from_features, release_features, score_flags, target_state
from bubble_bot.history_sources import archived_observations, audit_observations
from bubble_bot.history_ui import asof_discussion, episode_performance, portfolio_figure
from bubble_bot.pipeline import calendar


def observations():
    return pd.DataFrame([{"episode": "housing", "family": "demand", "metric": "housing_starts_saar_thousands",
                         "entity": "United States", "period_end": day, "available_date": day,
                         "value": value, "unit": "thousands_saar", "source_url": "https://example.org/release",
                         "source_archive_sha256": "a"*64, "vintage_status": "archived_release"}
                        for day, value in [("2005-01-03", 2000), ("2005-02-01", 2000), ("2005-03-01", 1800), ("2005-04-01", 1500)]])


def test_comparison_figure_omits_partial_models_and_keeps_benchmark_basis():
    dates = calendar().sessions_in_range("2024-01-02", "2024-01-05").tz_localize(None)
    returns = pd.DataFrame({"full": [.9, .01, -.02, .03], "partial": [np.nan, .01, .01, .01]}, index=dates)
    cash = pd.DataFrame({"full": [.5]*4}, index=dates)
    prices = pd.DataFrame({"QQQ": [100, 110, 90, 120]}, index=dates)
    figure = portfolio_figure(prices, returns, cash, dates[0], dates[-1], [])
    names = [trace.name for trace in figure.data]
    assert "partial" not in names and "QQQ buy & hold" in names
    model = next(trace for trace in figure.data if trace.name == "full" and trace.yaxis == "y")
    benchmark = next(trace for trace in figure.data if trace.name == "QQQ buy & hold")
    assert model.y[0] == 0 and benchmark.y[-1] == pytest.approx(.2)
    assert portfolio_figure(prices, returns[["partial"]], cash, dates[0], dates[-1], []) is None


def audited():
    return audit_observations(observations(), {"a"*64})


@pytest.mark.parametrize("heading,eligible", [("INDUSTRIAL PRODUCTION Percent change", False),
                                               ("CAPACITY UTILIZATION: MANUFACTURING Percent of capacity", True)])
def test_archived_utilization_requires_correct_table_not_just_plausible_number(tmp_path, heading, eligible):
    root = tmp_path / "research/capital_cycle"
    raw = root / "raw/fed_g17/table.html"
    raw.parent.mkdir(parents=True)
    raw.write_text("<html><body>" + heading + "</body></html>")
    rows = observations().iloc[:1].copy()
    rows["metric"] = "fed_g17_semiconductor_capacity_utilization"
    rows["family"] = "pricing_utilization"
    rows["unit"] = "percent"
    rows["value"] = 1.6
    rows["source_archive_sha256"] = digest(raw)
    rows.to_csv(root / "direct_observations.csv", index=False)
    pd.DataFrame({"episode": ["housing"]}).to_csv(root / "episode_manifest.csv", index=False)
    pd.DataFrame({"target": ["rollover"]}).to_csv(root / "economic_target_spec.csv", index=False)
    pd.DataFrame({"raw_path": [str(raw.relative_to(tmp_path))], "sha256": [digest(raw)]}).to_csv(root / "test_inventory.csv", index=False)
    _, audited_rows, _, _ = archived_observations(tmp_path)
    assert bool(audited_rows.iloc[0].source_eligible) is eligible
    if not eligible:
        assert "source_table_is_not_capacity_utilization" in audited_rows.iloc[0].audit_exclusion


def test_source_bytes_required_even_when_upstream_claims_eligible():
    rows = observations()
    rows["eligible_for_model"] = True
    result = audit_observations(rows, set())
    assert not result.source_eligible.any()
    assert result.audit_exclusion.str.contains("unverified_source_bytes").all()


def test_legacy_document_hash_is_admitted_only_if_bytes_were_verified():
    rows = observations()
    rows["accession_or_release_id"] = rows.source_archive_sha256
    rows["source_archive_sha256"] = ""
    assert audit_observations(rows, {"a"*64}).source_eligible.all()
    assert not audit_observations(rows, set()).source_eligible.any()


def test_implausible_values_and_unverified_index_rebasing_are_not_predictive_evidence():
    rows = observations()
    rows.loc[0, "value"] = 2.
    rows.loc[1, "unit"] = "index"
    result = audit_observations(rows, {"a"*64})
    assert not result.iloc[0].source_eligible
    assert "implausible" in result.iloc[0].audit_exclusion
    assert not result.iloc[1].trend_comparable


def test_available_date_not_reference_period_controls_inclusion():
    rows = observations()
    rows["period_end"] = "1999-01-01"
    data = audit_observations(rows, {"a"*64})
    result = release_features(data, pd.to_datetime(["2000-01-03", "2005-03-04"]))
    assert pd.isna(result.iloc[0]["demand.level"])
    assert result.iloc[1]["demand.level"] == 1800


def test_one_exchange_session_delay_is_conservative_and_weekend_aware():
    sessions = calendar().sessions_in_range("2005-01-03", "2005-01-14").tz_localize(None)
    assert availability_day("2005-01-07", sessions, 1) == pd.Timestamp("2005-01-10")
    data = audited()
    result = release_features(data, pd.to_datetime(["2005-04-01", "2005-04-04"]), publication_lag=1)
    assert result.iloc[0]["demand.level"] == 1800
    assert result.iloc[1]["demand.level"] == 1500


def test_future_values_do_not_change_earlier_states():
    first = audited()
    changed = first.copy()
    changed.loc[changed.available_date.ge("2005-04-01"), "value"] = 999999
    origins = pd.to_datetime(["2005-02-04", "2005-03-04"])
    pd.testing.assert_frame_equal(release_features(first, origins), release_features(changed, origins))


def test_stale_and_absent_data_are_unknown_not_successful_all_clears():
    result = release_features(audited(), pd.to_datetime(["2007-01-05"]))
    assert flags_from_features(result).isna().all().all()
    missing = release_features(audited().iloc[:0], pd.to_datetime(["2005-03-04"]))
    assert flags_from_features(missing).isna().all().all()
    assert "coverage failure" in asof_discussion(flags_from_features(missing).iloc[0])


def test_single_observation_cannot_create_a_trend_warning():
    result = release_features(audited().iloc[:1], pd.to_datetime(["2005-01-07"]))
    assert pd.isna(result.iloc[0]["demand.drawdown"])
    assert flags_from_features(result).isna().all().all()


def test_confirmed_deterioration_needs_two_observed_deteriorating_dimensions():
    frame = pd.DataFrame({"demand.drawdown": [-.2, -.2], "financing.level": [np.nan, 30.]})
    result = flags_from_features(frame)
    assert pd.isna(result.loc[0, "confirmed_deterioration"])
    assert result.loc[1, "confirmed_deterioration"] == 1


def test_oil_supply_ratio_does_not_mix_different_release_snapshots():
    rows = observations().iloc[:2].copy()
    rows["metric"] = ["eia_steo_world_liquids_production", "eia_steo_world_liquids_consumption"]
    rows["value"] = [102., 100.]
    rows["unit"] = "million_barrels_per_day"
    result = release_features(audit_observations(rows, {"a"*64}), pd.to_datetime(["2005-02-04"]))
    assert pd.isna(result.iloc[0]["supply.excess"])


def test_nonoverlap_origins_are_selected_independently_of_warning_values():
    origins = pd.date_range("2020-01-03", periods=40, freq="W-FRI")
    frame = pd.DataFrame({"origin": origins, "warning": [i%2 for i in range(40)], "loss_21": [i%3==0 for i in range(40)], "below_200": 1.})
    first = score_flags(frame, "warning", "loss_21", horizon=21)
    frame.warning = 1 - frame.warning
    second = score_flags(frame, "warning", "loss_21", horizon=21)
    assert first["origins"] == second["origins"] < len(frame)
    assert first["base_rate"] == second["base_rate"]
    assert first["hits"] + first["false_alarms"] == first["warnings"]


def test_unmatured_outcomes_do_not_enter_warning_accuracy():
    frame = pd.DataFrame({"origin": pd.to_datetime(["2020-01-03", "2020-01-10"]), "warning": [1., 1.], "loss_21": [None, None], "below_200": 1.})
    result = score_flags(frame, "warning", "loss_21", horizon=21)
    assert result["origins"] == 0
    assert result["precision"] is None


def test_economic_labels_must_mature_and_post_event_origins_are_not_new_forecasts():
    day = pd.Timestamp("2005-01-03")
    event = pd.Timestamp("2005-06-01")
    assert target_state(day, event, pd.Timestamp("2005-12-31"), 182) is True
    assert target_state(event, event, pd.Timestamp("2005-12-31"), 182) is None
    assert target_state(day, pd.NaT, pd.Timestamp("2005-02-01"), 182) is None
    assert target_state(day, pd.NaT, pd.Timestamp("2005-12-31"), 182) is False


def test_full_episode_comparison_does_not_hide_missing_early_history():
    dates = calendar().sessions_in_range("2020-01-02", "2020-01-10").tz_localize(None)
    prices = pd.DataFrame({"SPY": np.arange(len(dates))+100.}, index=dates)
    returns = pd.DataFrame({"model": [np.nan, *([.01]*(len(dates)-1))]}, index=dates)
    result = episode_performance(prices, returns, returns, dates[0], dates[-1], [])
    assert pd.isna(result.iloc[0].Return)
    assert not result.iloc[0]["Full window"]
    assert result.iloc[1]["Full window"]


def test_asof_discussion_ignores_future_outcome_fields():
    row = {rule: np.nan for rule in ("demand_rollover", "utilization_pressure", "supply_pressure", "financing_tightening", "confirmed_deterioration")}
    first = asof_discussion(row)
    changed = copy.deepcopy(row)
    changed["future_126.return"] = -.99
    assert asof_discussion(changed) == first


@pytest.mark.parametrize("severity", [.8, 1., 1.2])
def test_sensitivity_is_fixed_not_selected_using_realized_outcomes(severity):
    features = pd.DataFrame({"demand.drawdown": [-.15]})
    assert flags_from_features(features, severity).demand_rollover.iloc[0] == 1
