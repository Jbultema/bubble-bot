"""Import archived economic releases with byte receipts and conservative availability."""

import io
import re
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from lxml import html

from bubble_bot.contracts import digest, now, write_json

FAMILIES = ("demand", "capacity", "pricing_utilization", "financing", "monetization", "commitment_overhang")
VINTAGES = {"archived_release", "filing_as_reported", "immutable_transaction_record"}
BOUNDS = {
    "housing_starts_saar_thousands": (100, 4000),
    "housing_permits_saar_thousands": (100, 4000),
    "housing_completions_saar_thousands": (100, 4000),
    "housing_new_home_months_supply": (1, 40),
    "housing_new_home_median_sales_price": (50000, 2000000),
    "fed_g17_semiconductor_capacity_utilization": (0, 110),
    "sloos_mortgage_credit_tightening": (-100, 100),
}


def truth(value):
    return str(value).strip().lower() in {"true", "1"}


def archived_observations(trade_root):
    """Do not inherit another research pipeline's eligibility claim unchecked."""
    root = Path(trade_root).resolve()
    source = root / "research/capital_cycle"
    inputs = {name: digest(source / name) for name in ("direct_observations.csv", "episode_manifest.csv", "economic_target_spec.csv")}
    observations = pd.read_csv(source / "direct_observations.csv", keep_default_na=False)
    episodes = pd.read_csv(source / "episode_manifest.csv", keep_default_na=False)
    receipts, verified_hashes, utilization_tables = [], set(), {}
    for inventory in sorted(source.glob("*inventory.csv")):
        inputs[str(inventory.relative_to(source))] = digest(inventory)
        frame = pd.read_csv(inventory, keep_default_na=False)
        if not {"raw_path", "sha256"}.issubset(frame):
            continue
        for raw, expected in frame[["raw_path", "sha256"]].drop_duplicates().itertuples(index=False, name=None):
            if len(str(expected)) != 64 or not raw:
                continue
            path = (root / raw).resolve()
            valid = path.is_relative_to(source) and path.is_file() and digest(path) == expected
            receipts.append({"inventory": inventory.name, "source_sha256": expected,
                             "raw_path": str(path.relative_to(root)) if path.is_relative_to(root) else "outside_source_root",
                             "byte_identity_verified": valid})
            if valid:
                verified_hashes.add(expected)
                if path.suffix.lower() in {".html", ".htm"} and "fed_g17" in str(path):
                    text = re.sub(r"\s+", " ", html.fromstring(path.read_bytes()).text_content()).lower()
                    utilization_tables[expected] = "percent of capacity" in text and "capacity utilization:" in text
    audited = audit_observations(observations, verified_hashes)
    wrong_table = audited.metric.eq("fed_g17_semiconductor_capacity_utilization") & audited.verified_document_sha256.map(utilization_tables).eq(False)
    audited.loc[wrong_table, "source_eligible"] = False
    audited.loc[wrong_table, "audit_exclusion"] = audited.loc[wrong_table, "audit_exclusion"].map(lambda s: (s + ";" if s else "") + "source_table_is_not_capacity_utilization")
    for name, expected in inputs.items():
        if digest(source / name) != expected:
            raise ValueError("Historical source files changed during import")
    return episodes, audited, receipts, inputs


def audit_observations(frame, verified_hashes):
    required = {"episode", "family", "metric", "entity", "period_end", "available_date", "value", "unit",
                "source_url", "source_archive_sha256", "vintage_status"}
    if not required.issubset(frame):
        raise ValueError("Historical observation contract is incomplete")
    data = frame.copy()
    data["available_date"] = pd.to_datetime(data.available_date, errors="coerce", format="mixed")
    data["period_end"] = pd.to_datetime(data.period_end, errors="coerce", format="mixed")
    data["value"] = pd.to_numeric(data.value, errors="coerce")
    data["verified_document_sha256"] = [r["source_archive_sha256"] or r.get("accession_or_release_id", "") for r in data.to_dict("records")]
    decisions = []
    for row in data.to_dict("records"):
        reasons = []
        if row["verified_document_sha256"] not in verified_hashes:
            reasons.append("unverified_source_bytes")
        if row["vintage_status"] not in VINTAGES:
            reasons.append("original_vintage_unverified")
        if pd.isna(row["available_date"]) or pd.isna(row["period_end"]) or row["available_date"] < row["period_end"]:
            reasons.append("invalid_availability")
        if not np.isfinite(row["value"]):
            reasons.append("nonfinite_value")
        if "eligible_for_model" in row and not truth(row["eligible_for_model"]):
            reasons.append("upstream_excluded")
        if row["family"] not in FAMILIES:
            reasons.append("unregistered_family")
        if row["metric"] in BOUNDS:
            lo, hi = BOUNDS[row["metric"]]
            if not lo <= row["value"] <= hi:
                reasons.append("implausible_level_requires_source_review")
        decisions.append(";".join(reasons))
    data["audit_exclusion"] = decisions
    data["source_eligible"] = data.audit_exclusion.eq("")
    # Release index levels can be rebased. A raw cross-release ratio is not a growth rate.
    data["trend_comparable"] = ~data.unit.eq("index")
    data["quality_qualification"] = np.where(data.trend_comparable, "as_published_release_not_independently_reextracted",
                                              "index_base_unverified_no_cross_release_growth")
    data["row_id"] = [f"release-{i:05d}" for i in range(len(data))]
    return data.sort_values(["episode", "available_date", "period_end", "metric"]).reset_index(drop=True)


def nasdaq_history(destination):
    """Separate price index, never silently spliced onto QQQ or presented as total return."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQCOM&cosd=1990-01-01&coed=2004-12-31"
    response = requests.get(url, timeout=60, headers={"User-Agent": "bubble-bot public historical research"})
    response.raise_for_status()
    raw = destination / "NASDAQCOM.csv"
    raw.write_bytes(response.content)
    frame = pd.read_csv(io.BytesIO(response.content))
    if "NASDAQCOM" not in frame or len(frame) < 1000:
        raise ValueError("Unexpected official index response")
    series = pd.Series(pd.to_numeric(frame.NASDAQCOM, errors="coerce").to_numpy(),
                       index=pd.to_datetime(frame.iloc[:, 0]), name="NASDAQCOM").dropna()
    if not series.index.is_unique or not series.gt(0).all():
        raise ValueError("Invalid historical price index")
    series.to_frame().to_parquet(destination / "prices.parquet")
    write_json(destination / "manifest.json", {"captured_at": now(), "source_url": url,
               "source_page": "https://fred.stlouisfed.org/series/NASDAQCOM", "raw_sha256": digest(raw),
               "artifacts": {"prices.parquet": digest(destination / "prices.parquet")},
               "semantics": "Nasdaq Composite price index; not QQQ, not dividend-reinvested, current retrieved historical observations"})
    return destination
