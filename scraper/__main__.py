"""Command-line entry point.  Run `python -m scraper --help`.

    python -m scraper fetch                        # new snapshot, full config limits
    python -m scraper fetch --max-per-model 2      # tiny test run
    python -m scraper fetch --snapshot-id 20261108T165012Z   # resume a snapshot
    python -m scraper fetch --new-prices-only --snapshot-id ID   # only new-car pricelists
    python -m scraper parse                        # raw files -> listings + new_prices .parquet/.csv
    python -m scraper prune --snapshot-id ID       # after editing the model list mid-snapshot
    python -m scraper report                       # parquet -> reports/quality_report.md
    python -m scraper status                       # progress of every snapshot
"""

from __future__ import annotations

import argparse
import sys

import pandas as pd

from scraper.config import load_config
from scraper.logging_setup import setup_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scraper", description="PakWheels used-car scraper")
    parser.add_argument("--config", default=None, help="path to config.yaml (default: project root)")
    sub = parser.add_subparsers(dest="command", required=True)

    f = sub.add_parser("fetch", help="stage 1: download search + listing pages")
    f.add_argument("--snapshot-id", help="resume this snapshot instead of starting a new one")
    f.add_argument("--max-per-model", type=int, help="override max_listings_per_model (e.g. 2 for a test)")
    f.add_argument("--models", help="comma-separated model slugs to include, e.g. corolla,civic")
    f.add_argument("--new-prices-only", action="store_true",
                   help="only fetch the new-car pricelist pages (one per brand), skip used listings")

    p = sub.add_parser("parse", help="stage 2: raw pages -> data/processed/listings + new_prices .parquet")
    p.add_argument("--snapshot-id", action="append", help="only these snapshots (repeatable); default all")

    pr = sub.add_parser("prune", help="drop not-yet-downloaded listings of models no longer in config.yaml")
    pr.add_argument("--snapshot-id", required=True)
    pr.add_argument("--dry-run", action="store_true", help="only show what would be removed")

    sub.add_parser("report", help="write reports/quality_report.md from the parsed data")
    sub.add_parser("status", help="show progress per snapshot")

    args = parser.parse_args(argv)
    cfg = load_config(args.config) if args.config else load_config()
    log = setup_logging(cfg.log_dir)

    # Imported here so `--help` stays fast and doesn't need every dependency.
    from scraper.state import StateDB
    state = StateDB(cfg.state_db)
    try:
        if args.command == "fetch":
            from scraper.fetch import AlreadyRunningError, Fetcher, new_snapshot_id, single_instance_lock
            targets = cfg.models
            if args.models:
                wanted = {m.strip().lower() for m in args.models.split(",")}
                targets = [t for t in targets if t.model in wanted]
                if not targets:
                    log.error("no configured model matches --models %s", args.models)
                    return 2
            cap = args.max_per_model or cfg.max_listings_per_model
            try:
                with single_instance_lock(cfg.data_dir / "fetch.lock"):
                    Fetcher(cfg, args.snapshot_id or new_snapshot_id(), state).run(
                        targets, cap, used=not args.new_prices_only)
            except AlreadyRunningError as e:
                log.error("%s. Wait for it to finish (or stop it) before starting another.", e)
                return 1

        elif args.command == "parse":
            from scraper.pipeline import build_dataset, build_new_prices, write_outputs
            df = build_dataset(cfg, state, args.snapshot_id)
            write_outputs(cfg, df)
            write_outputs(cfg, build_new_prices(cfg, state, args.snapshot_id), name="new_prices")

        elif args.command == "prune":
            # Same scope strings the fetcher writes: "make/model" or "make/model/city".
            keep = {f"{t.make}/{t.model}" + (f"/{c}" if c else "") for t in cfg.models for c in (cfg.cities or [None])}
            removed = state.prune_pending(args.snapshot_id, keep, dry_run=args.dry_run)
            verb = "would remove" if args.dry_run else "removed"
            if not removed:
                log.info("nothing to prune: every pending listing belongs to a configured model")
            for scope, n in sorted(removed.items()):
                log.info("%s %d pending listings of %s (not in config.yaml)", verb, n, scope)

        elif args.command == "report":
            from scraper.quality import write_report
            df = pd.read_parquet(cfg.processed_dir / "listings.parquet")
            path = write_report(df, cfg.report_dir / "quality_report.md", cfg.quality)
            log.info("wrote %s", path)

        elif args.command == "status":
            for sid in state.snapshot_ids():
                print(sid, state.summary(sid))
    finally:
        state.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
