"""Repeatable historical diagnostics, never structural skill by proxy."""

from pathlib import Path

import pandas as pd

from bubble_bot.contracts import AUTHORITY, digest, now, write_json
from bubble_bot.pipeline import latest
from bubble_bot.research import replay_recent, walk_forward


def research(root):
    root = Path(root)
    state, source = latest(root)
    if not state:
        raise ValueError("A verified current run is required")
    prices = pd.read_parquet(source / "prices.parquet")
    features = pd.read_parquet(source / "features.parquet")
    folder = root / "reports/validation" / pd.Timestamp(now()).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True, exist_ok=False)
    results = [walk_forward(features, prices, horizon=h) for h in (20, 60)]
    pd.DataFrame([row for result in results for row in result["records"]]).to_csv(
        folder / "walk_forward.csv", index=False
    )
    pd.DataFrame(replay_recent(features, prices)).to_csv(folder / "recent_40_sessions.csv", index=False)
    write_json(
        folder / "summary.json",
        {
            "summary": [row for result in results for row in result["summary"]],
            "source_run": state["run_id"],
            "source_manifest_sha256": digest(source / "manifest.json"),
            "structural_skill": "not_established",
            "probability_status": "not_calibrated",
            "structural_ablation": "blocked_missing_historical_structural_features",
            "recent_replay": "40 price-only reconstructions; not original forecasts",
            "conclusion": "No portfolio authority. Compare both methods with contemporaneous unconditional baselines; do not select retrospectively.",
        },
    )
    write_json(
        folder / "manifest.json",
        {
            "authority": AUTHORITY,
            "created_at": now(),
            "source_run_manifest_sha256": digest(source / "manifest.json"),
            "artifacts": {p.name: digest(p) for p in folder.iterdir() if p.is_file()},
        },
    )
    write_json(
        root / "reports/validation/latest.json",
        {"report": str(folder.resolve()), "manifest_sha256": digest(folder / "manifest.json")},
    )
    return folder
