"""Official issuer HTML-table captures. Newly captured does not mean newly announced."""

import json
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path

import pandas as pd
import requests

from bubble_bot.contracts import digest, now, write_json
from bubble_bot.structural import capital_efficiency

SOURCES = [
    {
        "ticker": "MSFT",
        "url": "https://www.microsoft.com/en-us/investor/earnings/fy-2027-q1/press-release-webcast/",
        "published_date": "2026-10-28",
        "period_start": "2026-07-01",
        "period_end": "2026-09-30",
        "year": 2026,
        "revenue_label": "Total revenue",
        "cash_label": "Net cash from operations",
        "capex_label": "Additions to property and equipment",
        "proceeds_label": None,
        "unit_multiplier": 1000000,
        "currency": "USD",
    },
    {
        "ticker": "AMZN",
        "url": "https://ir.aboutamazon.com/news-release/news-release-details/2026/Amazon-com-Announces-Third-Quarter-Results/default.aspx",
        "published_date": "2026-10-29",
        "period_start": "2026-07-01",
        "period_end": "2026-09-30",
        "year": 2026,
        "revenue_label": "Total net sales",
        "cash_label": "Net cash provided by (used in) operating activities",
        "capex_label": "Purchases of property and equipment",
        "proceeds_label": "Proceeds from property and equipment sales and incentives",
        "unit_multiplier": 1000000,
        "currency": "USD",
    },
]


def normalized(value):
    return " ".join(str(value).split()).casefold()


def amount(value):
    text = str(value).strip().replace("$", "").replace(",", "")
    negative = text.startswith("(")
    text = text.strip("() ")
    try:
        parsed = Decimal(text)
        if not parsed.is_finite():
            raise ValueError("Nonfinite financial amount")
        return float(-parsed if negative else parsed)
    except InvalidOperation as exc:
        raise ValueError("Invalid financial amount") from exc


def table_cell(tables, label, year):
    matches = []
    for table in tables:
        for row_number in range(len(table)):
            if normalized(table.iloc[row_number, 0]) != normalized(label):
                continue
            for column_number in range(1, len(table.columns)):
                column = table.columns[column_number]
                headings = list(column) if isinstance(column, tuple) else []
                headings += table.iloc[: min(5, row_number), column_number].tolist()
                has_year = any(str(v).strip() == str(year) for v in headings)
                quarterly = any("threemonthsended" in normalized(v).replace(" ", "") for v in headings)
                if has_year and quarterly:
                    matches.append(amount(table.iloc[row_number, column_number]))
    matches = sorted(set(matches))
    if len(matches) != 1:
        raise ValueError(f"Expected one duration-matched {year} quarter cell for {label}; found {len(matches)}")
    return matches[0]


def parse_release(html, source):
    tables = pd.read_html(StringIO(html))
    year = source["year"]
    scale = source["unit_multiplier"]
    values, previous = {}, {}
    for metric, field in (
        ("revenue", "revenue_label"),
        ("operating_cash", "cash_label"),
        ("gross_cash_capex", "capex_label"),
    ):
        values[metric] = table_cell(tables, source[field], year) * scale
        previous[metric] = table_cell(tables, source[field], year - 1) * scale
    values["gross_cash_capex"] = abs(values["gross_cash_capex"])
    previous["gross_cash_capex"] = abs(previous["gross_cash_capex"])
    proceeds = table_cell(tables, source["proceeds_label"], year) * scale if source["proceeds_label"] else 0.0
    old_proceeds = table_cell(tables, source["proceeds_label"], year - 1) * scale if source["proceeds_label"] else 0.0
    capex = values["gross_cash_capex"] - proceeds
    prior_capex = previous["gross_cash_capex"] - old_proceeds
    if capex < 0 or prior_capex <= 0:
        raise ValueError("Unusable net investment comparison")
    return {
        **values,
        **capital_efficiency(values["revenue"], capex, values["operating_cash"]),
        "cash_capex": capex,
        "prior_year_cash_capex": prior_capex,
        "capex_yoy": capex / prior_capex - 1,
        "proceeds": proceeds,
        "currency": source["currency"],
        "cash_capex_definition": "Cash purchases less separately disclosed proceeds; excludes noncash finance leases",
        "ai_economics_established": False,
    }


def capture(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    receipts = []
    for source in SOURCES:
        row = {**source, "captured_at": now()}
        try:
            response = requests.get(
                source["url"],
                headers={"User-Agent": "bubble-bot research https://github.com/Jbultema/bubble-bot"},
                timeout=30,
            )
            row["http_status"] = response.status_code
            response.raise_for_status()
            path = destination / (source["ticker"] + ".html")
            path.write_bytes(response.content)
            metrics = parse_release(response.text, source)
            row |= {"status": "captured", "file": path.name, "sha256": digest(path), "metrics": metrics}
        except (requests.RequestException, ValueError, KeyError) as exc:
            row |= {"status": "unavailable", "error": str(exc)[:300]}
        receipts.append(row)
    write_json(
        destination / "manifest.json",
        {"captured_at": now(), "sources": receipts, "historical_availability_verified": False},
    )
    return receipts


def read(folder, as_of, store):
    folder = Path(folder)
    meta = json.loads((folder / "manifest.json").read_text())
    results = []
    for row in meta["sources"]:
        if row["status"] != "captured" or pd.Timestamp(row["captured_at"]) > pd.Timestamp(as_of):
            continue
        file = folder / row["file"]
        if digest(file) != row["sha256"]:
            raise ValueError("Issuer release source mutation")
        metrics = parse_release(file.read_text(), row)
        if metrics != row["metrics"]:
            raise ValueError("Issuer release parser result changed; recapture with the current version")
        result = {
            "ticker": row["ticker"],
            "period_start": row["period_start"],
            "period_end": row["period_end"],
            "duration_days": (pd.Timestamp(row["period_end"]) - pd.Timestamp(row["period_start"])).days,
            "available_at": row["captured_at"],
            "source_url": row["url"],
            "source_sha256": row["sha256"],
            "qualification": "Reported consolidated quarter; cash capex excludes noncash leases. Not AI-specific ROIC or historical-vintage evidence.",
            **metrics,
        }
        results.append(result)
        direction = -1 if metrics["capex_yoy"] > 0 else 1
        store.add(
            {
                "event_id": row["ticker"] + ":cash-capex:" + row["period_end"],
                "source_url": row["url"],
                "source_sha256": row["sha256"],
                "observation_at": row["period_end"] + "T23:59:59Z",
                "published_at": row["published_date"] + "T23:59:59Z",
                "available_at": row["captured_at"],
                "statement_type": "derived_metric",
                "pillar": "P04",
                "source_tier": 2,
                "verification": "verified",
                "extraction_version": "issuer-quarter-tables-1",
                "summary": f"{row['ticker']} reported consolidated quarterly cash capex of ${metrics['cash_capex'] / 1e9:.2f}bn, {metrics['capex_yoy']:+.1%} year-on-year. This is not AI-only investment.",
                "impacts": [{"hypothesis": "H11", "direction": direction, "strength": 0.6}],
                "publication_precision": "date_only_conservative_end_of_day",
                "novelty": "newly_captured_not_newly_announced",
            }
        )
    return results
