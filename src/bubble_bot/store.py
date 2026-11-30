"""Append-only bitemporal evidence and frozen forecasts in transactional SQLite."""

import json
import sqlite3
from pathlib import Path

import pandas as pd

from bubble_bot.contracts import canonical, finite, key, now, safe_url, stamp
from bubble_bot.registry import HYPOTHESES


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY, event_id TEXT, available TEXT, payload TEXT);
          CREATE TABLE IF NOT EXISTS forecasts(id TEXT PRIMARY KEY, created TEXT, payload TEXT);
          CREATE TABLE IF NOT EXISTS outcomes(id TEXT PRIMARY KEY, payload TEXT);
          CREATE TABLE IF NOT EXISTS scenarios(id TEXT PRIMARY KEY, created TEXT, payload TEXT);
        """)

    def close(self):
        self.db.close()

    def save_scenario(self, payload):
        row = dict(payload)
        if not isinstance(row.get("name"), str) or not 1 <= len(row["name"].strip()) <= 100:
            raise ValueError("A concise scenario name is required")
        if not isinstance(row.get("conditions"), str) or not 10 <= len(row["conditions"]) <= 3000:
            raise ValueError("Explicit observable conditions are required")
        if row.get("horizon_months") not in {3, 6, 12, 24, 36}:
            raise ValueError("Invalid structural scenario horizon")
        if row.get("probability") is not None or row.get("authority") != "planning_only":
            raise ValueError("User scenarios are planning assumptions, not calibrated forecasts or orders")
        parent = row.get("prior_revision_id")
        if parent and not self.db.execute("SELECT 1 FROM scenarios WHERE id=?", (parent,)).fetchone():
            raise ValueError("Unknown prior scenario revision")
        row["created_at"] = now()
        row["id"] = key(row)
        with self.db:
            self.db.execute("INSERT INTO scenarios VALUES(?,?,?)", (row["id"], row["created_at"], canonical(row)))
        return row

    def scenarios(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT payload FROM scenarios ORDER BY created")]

    def add(self, item):
        item = dict(item)
        required = {
            "event_id",
            "source_url",
            "source_sha256",
            "published_at",
            "available_at",
            "observation_at",
            "statement_type",
            "summary",
            "pillar",
            "source_tier",
            "verification",
            "impacts",
        }
        if not required <= item.keys():
            raise ValueError("Incomplete source-bound evidence")
        if not isinstance(item["event_id"], str) or not 1 <= len(item["event_id"]) <= 250:
            raise ValueError("A stable economic event identity is required")
        if type(item["source_tier"]) is not int or not isinstance(item["impacts"], list):
            raise ValueError("Explicit source tier and impact list required")
        safe_url(item["source_url"])
        if len(item["source_sha256"]) != 64 or any(c not in "0123456789abcdef" for c in item["source_sha256"]):
            raise ValueError("A SHA256 of the actual source is required")
        published, available = stamp(item["published_at"]), stamp(item["available_at"])
        if published > available or available > stamp(now()):
            raise ValueError("Future or inverted availability")
        stamp(item["observation_at"])
        if "review_after" in item and stamp(item["review_after"]) < available:
            raise ValueError("Evidence review deadline cannot precede availability")
        if item["statement_type"] not in {"observed_fact", "reported_claim", "derived_metric", "analytical_inference"}:
            raise ValueError("Invalid evidence type")
        if item["source_tier"] not in range(1, 6) or item["verification"] not in {"verified", "unverified"}:
            raise ValueError("Invalid source qualification")
        for impact in item["impacts"]:
            if type(impact.get("direction")) is not int:
                raise ValueError("Impact direction cannot be a boolean or floating-point value")
            if impact["hypothesis"] not in HYPOTHESES or impact["direction"] not in {-1, 1}:
                raise ValueError("Invalid hypothesis impact")
            if not finite(impact["strength"]) or not 0 < impact["strength"] <= 1:
                raise ValueError("Impact strength must be in (0,1]")
        item["ingested_at"] = now()
        item["id"] = key({k: v for k, v in item.items() if k not in {"id", "ingested_at"}})
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO evidence VALUES(?,?,?,?)",
                (item["id"], item["event_id"], available.isoformat(), canonical(item)),
            )
        return item["id"]

    def evidence(self, as_of):
        cutoff = stamp(as_of)
        rows = [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM evidence ORDER BY available,id")]
        return [r for r in rows if stamp(r["available_at"]) <= cutoff]

    def freeze(self, payload):
        payload = dict(payload)
        created = stamp(payload["created_at"])
        if created > stamp(now()) or (stamp(now()) - created).total_seconds() > 300:
            raise ValueError("Prospective forecasts must be registered now, not backdated")
        if payload.get("authority") != "research_only" or payload.get("target") != "QQQ_further_close_loss":
            raise ValueError("Only explicit research forecast targets are supported")
        if type(payload.get("horizon_sessions")) is not int or payload.get("horizon_sessions") not in {
            5,
            20,
            60,
            126,
            252,
            504,
        }:
            raise ValueError("Unsupported forecast horizon")
        if not finite(payload.get("loss_threshold")) or not 0 < payload["loss_threshold"] < 1:
            raise ValueError("Invalid target threshold")
        probability = payload.get("probability")
        if probability is not None and (not finite(probability) or not 0 < probability < 1):
            raise ValueError("Probability must be explicitly elicited in (0,1), or null")
        payload["id"] = key(payload)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO forecasts VALUES(?,?,?)",
                (payload["id"], created.isoformat(), canonical(payload)),
            )
        return payload["id"]

    def forecasts(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT payload FROM forecasts ORDER BY created")]

    def evaluate(self, prices, calendar, as_of=None):
        from bubble_bot.research import forward_outcome

        cutoff = stamp(as_of or now())
        resolved = []
        for row in self.forecasts():
            old = self.db.execute("SELECT payload FROM outcomes WHERE id=?", (row["id"],)).fetchone()
            if old:
                resolved.append(json.loads(old[0]))
                continue
            created = stamp(row["created_at"])
            sessions = calendar.sessions_in_range(created.date(), (created + pd.Timedelta(days=1600)).date())
            sessions = [d for d in sessions if calendar.session_close(d) > created]
            h = row["horizon_sessions"]
            if len(sessions) <= h or calendar.session_close(sessions[h]) > cutoff:
                continue
            expected = pd.DatetimeIndex(sessions[: h + 1]).tz_localize(None)
            path = prices.reindex(expected)
            if path.isna().any():
                continue
            outcome = forward_outcome(path, h)
            hit = outcome["additional_drawdown"] <= -row["loss_threshold"]
            p = row.get("probability")
            result = {
                "forecast_id": row["id"],
                "evaluated_at": now(),
                "outcome": hit,
                "path_sha256": key([(str(d.date()), float(v)) for d, v in path.items()]),
                "brier": (p - int(hit)) ** 2 if p is not None else None,
                **outcome,
            }
            with self.db:
                self.db.execute("INSERT INTO outcomes VALUES(?,?)", (row["id"], canonical(result)))
            resolved.append(result)
        return resolved
