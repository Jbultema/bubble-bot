"""Manual research CLI; no schedulers, allocations or execution commands."""

import argparse
import json
from pathlib import Path

from bubble_bot.adapters import capture_sec
from bubble_bot.contracts import digest, now
from bubble_bot.pipeline import calendar, latest, run
from bubble_bot.store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "run-daily-update",
            "daily-review",
            "weekly-review",
            "status",
            "refresh-sec",
            "refresh-issuer-releases",
            "import-evidence",
            "publish-state",
            "historical-analogs",
            "register-forecast",
            "evaluate-forecasts",
            "validate-history",
            "research-hypotheses",
            "capture-index-history",
            "create-scenario",
        ],
    )
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--workspace", type=Path, default=Path.home() / "repos/portfolio-lab")
    parser.add_argument("--trade-root", type=Path, default=Path.home() / "repos/trade-bot")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--context", type=Path)
    parser.add_argument("--file", type=Path)
    parser.add_argument("--horizon", type=int, default=60)
    parser.add_argument("--loss-threshold", type=float, default=0.1)
    parser.add_argument("--refresh-sources", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command == "research-hypotheses":
        from bubble_bot.historical_lab import run_history

        print(run_history(root, args.trade_root))
    elif args.command == "capture-index-history":
        import pandas as pd

        from bubble_bot.history_sources import nasdaq_history

        print(nasdaq_history(root / "data/history" / pd.Timestamp(now()).strftime("%Y%m%dT%H%M%S%fZ")))
    elif args.command == "validate-history":
        from bubble_bot.validation import research

        print(research(root))
    elif args.command in {"run-daily-update", "daily-review", "weekly-review"}:
        folder = run(
            root,
            args.workspace,
            bundle=args.bundle,
            context=args.context,
            refresh_sources=args.refresh_sources,
            cadence="weekly" if args.command == "weekly-review" else "daily",
        )
        print(
            json.dumps(
                {
                    "report": str(folder),
                    "manifest_sha256": digest(folder / "manifest.json"),
                    "authority": "advisory_only",
                }
            )
        )
    elif args.command == "refresh-issuer-releases":
        import pandas as pd

        from bubble_bot.issuer_releases import capture

        folder = root / "data/issuer-releases" / pd.Timestamp(now()).strftime("%Y%m%dT%H%M%S%fZ")
        print(json.dumps(capture(folder), indent=2))
    elif args.command == "refresh-sec":
        import pandas as pd

        folder = root / "data/sec" / pd.Timestamp(now()).strftime("%Y%m%dT%H%M%S%fZ")
        print(json.dumps(capture_sec(folder), indent=2))
    elif args.command == "create-scenario":
        if not args.file:
            parser.error("--file with an explicit planning scenario is required")
        store = Store(root / "data/evidence.sqlite")
        try:
            print(json.dumps(store.save_scenario(json.loads(args.file.read_text())), indent=2))
        finally:
            store.close()
    elif args.command == "import-evidence":
        if not args.file:
            parser.error("--file with a list of source-bound evidence objects is required")
        store = Store(root / "data/evidence.sqlite")
        try:
            print(json.dumps([store.add(item) for item in json.loads(args.file.read_text())]))
        finally:
            store.close()
    elif args.command == "register-forecast":
        state, _ = latest(root)
        if not state or state["stale_prices"]:
            parser.error("A current, verified completed-session run is required")
        store = Store(root / "data/evidence.sqlite")
        try:
            print(
                store.freeze(
                    {
                        "created_at": now(),
                        "target": "QQQ_further_close_loss",
                        "horizon_sessions": args.horizon,
                        "loss_threshold": args.loss_threshold,
                        "probability": None,
                        "authority": "research_only",
                        "source_run_id": state["run_id"],
                        "source_sha256": digest(root / "reports/latest.json"),
                    }
                )
            )
        finally:
            store.close()
    else:
        state, folder = latest(root)
        if not state:
            parser.error("No verified run; use run-daily-update")
        if args.command == "historical-analogs":
            print(json.dumps(state["analogs"], indent=2))
        elif args.command == "evaluate-forecasts":
            import pandas as pd

            store = Store(root / "data/evidence.sqlite")
            try:
                print(json.dumps(store.evaluate(pd.read_parquet(folder / "prices.parquet").QQQ, calendar()), indent=2))
            finally:
                store.close()
        else:
            print(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
