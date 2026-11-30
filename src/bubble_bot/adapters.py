"""Read shared public research artifacts, never account state or snapshot pickles."""

import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

from bubble_bot.contracts import digest, now, stamp, write_json
from bubble_bot.features import validate_prices


def verified_file(root, name, artifacts):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file() or digest(path) != artifacts.get(name):
        raise ValueError("Shared artifact failed integrity check: " + name)
    return path


def latest_completed(calendar, at=None):
    at = stamp(at or now())
    days = calendar.sessions_in_range((at - pd.Timedelta(days=14)).date(), at.date())
    # Shared vendors use a 15-minute settlement allowance.
    return next(d for d in reversed(days) if calendar.session_close(d) + pd.Timedelta(minutes=15) <= at)


def shared_inputs(workspace, *, bundle=None, context=None):
    workspace = Path(workspace)
    pointer = json.loads((workspace / "reports/market-desk/latest.json").read_text())
    archive = Path(pointer["report"]).resolve()
    if digest(archive / "manifest.json") != pointer["manifest_sha256"]:
        raise ValueError("Published Portfolio Lab pointer mismatch")
    meta = json.loads((archive / "manifest.json").read_text())
    if bundle is None:
        options = []
        for path in (workspace / "reports/operations/jobs").glob("*/bundles/trade-bot/manifest.json"):
            item = json.loads(path.read_text())
            if item.get("system") == "trade-bot":
                options.append((item["data_end"], item["created_at_utc"], path.parent))
        if not options:
            raise ValueError("No shared Trade Bot price export; run Portfolio Lab Update all first")
        bundle = max(options)[2]
    bundle = Path(bundle)
    bundle_meta = json.loads((bundle / "manifest.json").read_text())
    if bundle_meta.get("system") != "trade-bot" or bundle_meta.get("authority") != "research_only":
        raise ValueError("Only public Trade Bot research price exports are admitted")
    prices = pd.read_parquet(verified_file(bundle, "prices.parquet", bundle_meta["artifacts"]))
    validate_prices(prices)
    if str(prices.index[-1].date()) != bundle_meta["data_end"]:
        raise ValueError("Price export end date mismatch")
    root = Path(context) if context else archive / "context"
    context_meta = (
        json.loads((root / "trade-bot/manifest.json").read_text())
        if (root / "trade-bot/manifest.json").exists()
        else None
    )
    result = {}
    hashes = {
        "price_manifest": digest(bundle / "manifest.json"),
        "prices": digest(bundle / "prices.parquet"),
        "portfolio_manifest": digest(archive / "manifest.json"),
    }
    for short, name in (
        ("macro", "trade-bot/macro_context.json"),
        ("cycle_tracker", "trade-bot/cycle_context.json"),
        ("research", "trade-bot/interpretation_context.json"),
        ("event", "fundamental_event.json"),
    ):
        file = root / name
        if not file.exists():
            continue
        if context:
            if short == "event":
                # Event context from the synchronized job must have its own daily source receipt.
                daily_hash = json.loads(file.read_text()).get("daily_observation_manifest_sha256")
                if not daily_hash:
                    continue
            elif not context_meta or context_meta.get("context_artifacts", {}).get(Path(name).name) != digest(file):
                raise ValueError("Native context integrity mismatch")
        else:
            verified_file(archive, "context/" + name, meta["artifacts"])
        result[short] = json.loads(file.read_text())
        hashes[short] = digest(file)
    return (
        prices,
        result,
        {
            "hashes": hashes,
            "price_end": bundle_meta["data_end"],
            "price_start": str(prices.index[0].date()),
            "price_source": "shared_trade_bot_export",
            "price_revision_status": "Current adjusted-price capture; not original historical vintages",
            "capture_time": now(),
            "universe_status": "modern_selected_not_survivor_free",
        },
    )


def credit_state(context, as_of):
    macro = context.get("macro", {})
    if not macro or stamp(macro["captured_at_utc"]) > stamp(as_of):
        return {"status": "unavailable", "observations": []}
    series = next((s for s in macro.get("series", []) if s["id"] == "BAMLH0A0HYM2"), None)
    if not series:
        return {"status": "unavailable", "observations": []}
    rows = sorted(
        [o for o in series["observations"] if pd.Timestamp(o["observation_date"]).date() <= stamp(as_of).date()],
        key=lambda o: o["observation_date"],
    )
    if not rows:
        return {"status": "unavailable", "observations": []}
    age = (stamp(as_of).date() - pd.Timestamp(rows[-1]["observation_date"]).date()).days
    return {
        "status": "observed" if age <= 7 else "stale",
        "series": series["id"],
        "source_url": series["source_url"],
        "observation_date": rows[-1]["observation_date"],
        "latest_percent": rows[-1]["value"],
        "change_20_bp": 100 * (rows[-1]["value"] - rows[-21]["value"]) if len(rows) > 20 else None,
        "observations": rows,
        "age_days": age,
        "historical_replay_allowed": False,
        "qualification": "Broad high-yield spread; current revised capture, not AI issuer credit or original release vintage",
    }


def import_news(context, store):
    ids = []
    for item in context.get("event", {}).get("news", {}).get("items", []):
        title = item.get("display_title", item.get("title", ""))
        relevant = any(
            word in title.lower()
            for word in (
                "artificial intelligence",
                "data center",
                "datacenter",
                "nvidia",
                "coreweave",
                "openai",
                "anthropic",
                "hyperscaler",
            )
        )
        if not relevant or item.get("coverage") != "article_read" or not item.get("body_sha256"):
            continue
        ids.append(
            store.add(
                {
                    "event_id": "news:" + item.get("coverage_group", item["id"]),
                    "source_url": item["url"],
                    "source_sha256": item["body_sha256"],
                    "published_at": item["published_at_utc"],
                    "available_at": item["available_at_utc"],
                    "observation_at": item["published_at_utc"],
                    "statement_type": "reported_claim",
                    "summary": title,
                    "pillar": "P12",
                    "source_tier": 3,
                    "verification": "unverified",
                    "impacts": [],
                    "qualification": "Source article read upstream; no verified economic claim or directional impact extracted",
                }
            )
        )
    return ids


CIKS = {"MSFT": "0000789019", "AMZN": "0001018724", "GOOGL": "0001652044", "META": "0001326801", "NVDA": "0001045810"}


def capture_sec(destination, tickers=None, *, user_agent=None):
    """Official API only. An access denial is a gate, not a reason to use mirrors."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    agent = user_agent or os.getenv("SEC_USER_AGENT", "bubble-bot research https://github.com/Jbultema/bubble-bot")
    receipts = []
    for ticker in tickers or CIKS:
        if ticker not in CIKS:
            raise ValueError("Unknown issuer; register a verified SEC CIK first")
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIKS[ticker]}.json"
        row = {"ticker": ticker, "url": url, "captured_at": now()}
        try:
            response = requests.get(url, headers={"User-Agent": agent, "Accept": "application/json"}, timeout=30)
            row["http_status"] = response.status_code
            response.raise_for_status()
            payload = response.json()
            if int(payload["cik"]) != int(CIKS[ticker]) or not payload.get("facts"):
                raise ValueError("Issuer identity or XBRL facts mismatch")
            path = destination / (ticker + ".json")
            path.write_bytes(response.content)
            row |= {"status": "captured", "file": path.name, "sha256": digest(path)}
        except (requests.RequestException, ValueError, KeyError) as exc:
            row |= {"status": "unavailable", "error": type(exc).__name__}
        receipts.append(row)
        if row["status"] != "captured":
            break
        time.sleep(0.3)
    write_json(
        destination / "manifest.json",
        {"captured_at": now(), "sources": receipts, "historical_availability_verified": False},
    )
    return receipts


def company_financials(folder, *, as_of):
    """Select same-period USD annual/YTD cash-flow facts, preserving original scope."""
    folder = Path(folder)
    meta = json.loads((folder / "manifest.json").read_text())
    results = []
    for source in meta["sources"]:
        if source["status"] != "captured" or stamp(source["captured_at"]) > stamp(as_of):
            continue
        path = folder / source["file"]
        if digest(path) != source["sha256"]:
            raise ValueError("SEC source mutation")
        payload = json.loads(path.read_text())["facts"].get("us-gaap", {})
        tags = {
            "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
            "operating_cash": ["NetCashProvidedByUsedInOperatingActivities"],
            "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
        }
        values = {}
        for metric, candidates in tags.items():
            rows = []
            for tag in candidates:
                for row in payload.get(tag, {}).get("units", {}).get("USD", []):
                    if (
                        row.get("form") in {"10-Q", "10-K"}
                        and row.get("start")
                        and row.get("filed", "9999") <= str(stamp(as_of).date())
                    ):
                        rows.append({**row, "tag": tag})
            values[metric] = rows
        periods = {(r["start"], r["end"]) for r in values["capex"]}
        periods &= {(r["start"], r["end"]) for r in values["operating_cash"]}
        periods &= {(r["start"], r["end"]) for r in values["revenue"]}
        periods = [p for p in periods if 70 <= (pd.Timestamp(p[1]) - pd.Timestamp(p[0])).days <= 370]
        if not periods:
            continue
        period = max(periods, key=lambda p: (p[1], -pd.Timestamp(p[0]).value))
        selected = {
            m: max((r for r in rows if (r["start"], r["end"]) == period), key=lambda r: r["filed"])
            for m, rows in values.items()
        }
        from bubble_bot.structural import capital_efficiency

        row = {
            "ticker": source["ticker"],
            "period_start": period[0],
            "period_end": period[1],
            "duration_days": (pd.Timestamp(period[1]) - pd.Timestamp(period[0])).days,
            "filed": max(r["filed"] for r in selected.values()),
            "available_at": source["captured_at"],
            "source_url": source["url"],
            "source_sha256": source["sha256"],
            "facts": {m: {k: r.get(k) for k in ("val", "accn", "tag", "filed")} for m, r in selected.items()},
        }
        row.update(
            capital_efficiency(selected["revenue"]["val"], selected["capex"]["val"], selected["operating_cash"]["val"])
        )
        row["qualification"] = (
            "Consolidated duration-matched cash metrics; neither AI-specific ROIC nor original historical availability"
        )
        results.append(row)
    return results
