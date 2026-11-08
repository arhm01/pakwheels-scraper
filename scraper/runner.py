"""`python -m scraper run`: one complete, unattended weekly run.

    fetch (new snapshot, or resume an unfinished recent one)
      -> parse (cached) -> price history + new prices -> quality report
      -> health check -> delete old raw pages (only if healthy)
      -> macOS notification + logs/last_run.json

Designed to be started by the scheduler (see scraper/schedule.py), so it
must never need a human: it decides by itself whether to resume or start,
it never runs twice at once (lock file), and it tells you loudly when
something looks wrong instead of silently writing bad data.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

from scraper.config import Config
from scraper.state import StateDB

log = logging.getLogger("scraper.run")

# Health-check thresholds, for the newest snapshot only. Above these, the run
# still finishes and writes its data, but is reported as "warnings".
MAX_FAILED_SHARE = 0.05          # > 5% of pages failed to download
MAX_CORE_MISSING_SHARE = 0.05    # > 5% of new ads missing make/model/year/mileage
MAX_PRICE_MISSING_SHARE = 0.05   # > 5% missing a price that ISN'T "call for price"
CORE_FIELDS = ["make", "model", "model_year", "mileage_km"]


def choose_snapshot(cfg: Config, state: StateDB, now: datetime | None = None) -> tuple[str, bool]:
    """(snapshot_id, resuming). Resume the latest unfinished snapshot if it
    started within cfg.resume_within_hours; otherwise start a new one, so a
    snapshot never mixes data from different weeks."""
    from scraper.fetch import new_snapshot_id
    now = now or datetime.now(timezone.utc)
    unfinished = state.latest_unfinished()
    if unfinished is not None:
        started = datetime.fromisoformat(unfinished["started_at"])
        if now - started <= timedelta(hours=cfg.resume_within_hours):
            return unfinished["snapshot_id"], True
        log.warning("snapshot %s never finished and is older than %g h; leaving it as is "
                    "(its pages are still parsed) and starting a new one",
                    unfinished["snapshot_id"], cfg.resume_within_hours)
    return new_snapshot_id(now), False


def health_check(state: StateDB, snapshot_id: str, listings: pd.DataFrame) -> list[str]:
    """Plain-English warnings about the newest snapshot. Empty list = healthy."""
    warnings: list[str] = []
    for kind in ("search", "listing", "pricelist"):
        rows = state.rows(snapshot_id, kind=kind, status=None)
        failed = sum(r["status"] == "failed" for r in rows)
        if rows and failed / len(rows) > MAX_FAILED_SHARE:
            warnings.append(f"{failed}/{len(rows)} {kind} pages failed to download")

    new = listings[listings["snapshot_id"] == snapshot_id]
    if new.empty:
        warnings.append("no new ads were collected in this run")
        return warnings
    core_missing = new[CORE_FIELDS].isna().any(axis=1).mean()
    if core_missing > MAX_CORE_MISSING_SHARE:
        warnings.append(f"{core_missing:.0%} of new ads are missing make/model/year/mileage: "
                        "PakWheels may have changed its pages; check the parser")
    price_missing = (new["price_pkr"].isna() & new["price_flag"].ne("call_for_price")).mean()
    if price_missing > MAX_PRICE_MISSING_SHARE:
        warnings.append(f"{price_missing:.0%} of new ads have no price (not 'call for price')")
    return warnings


def notify(title: str, message: str) -> None:
    """Best-effort macOS notification; silently does nothing elsewhere."""
    if sys.platform != "darwin":
        return
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    try:
        subprocess.run(["osascript", "-e", f'display notification "{esc(message)}" with title "{esc(title)}"'],
                       timeout=10, check=False, capture_output=True)
    except Exception:  # a failed notification must never fail the run
        pass


def _write_status(cfg: Config, status: dict) -> None:
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    status["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (cfg.log_dir / "last_run.json").write_text(json.dumps(status, indent=2))


def run_weekly(cfg: Config, state: StateDB, dry_run: bool = False) -> int:
    """Exit code: 0 = ok, 1 = run did not complete, 2 = completed with warnings."""
    from scraper.fetch import AlreadyRunningError, Fetcher, single_instance_lock
    from scraper.pipeline import (build_dataset, build_new_prices, build_price_history,
                                  delete_raw_pages, write_outputs)
    from scraper.quality import write_report

    snapshot_id, resuming = choose_snapshot(cfg, state)
    log.info("run: %s snapshot %s", "resuming" if resuming else "new", snapshot_id)
    if dry_run:
        _write_status(cfg, {"status": "dry_run", "snapshot_id": snapshot_id, "resuming": resuming})
        log.info("dry run: nothing fetched")
        return 0

    try:
        with single_instance_lock(cfg.data_dir / "fetch.lock"):
            Fetcher(cfg, snapshot_id, state).run(cfg.models, cfg.max_listings_per_model)
            info = state.snapshot_info(snapshot_id)
            if info is None or info["finished_at"] is None:
                msg = f"Run {snapshot_id} did not finish (blocked or interrupted). It resumes on the next run."
                log.error(msg)
                _write_status(cfg, {"status": "incomplete", "snapshot_id": snapshot_id, "message": msg})
                notify("PakWheels scraper: run incomplete", msg)
                return 1

            listings = build_dataset(cfg, state)
            write_outputs(cfg, listings)
            write_outputs(cfg, build_price_history(cfg, state, listings), name="price_history")
            write_outputs(cfg, build_new_prices(cfg, state), name="new_prices")
            write_report(listings, cfg.report_dir / "quality_report.md", cfg.quality)
    except AlreadyRunningError as e:
        log.error("%s; not starting a second run", e)
        return 1

    new_ads = int((listings["snapshot_id"] == snapshot_id).sum())
    warnings = health_check(state, snapshot_id, listings)
    status = {"status": "warnings" if warnings else "ok", "snapshot_id": snapshot_id,
              "new_ads": new_ads, "total_ads": len(listings), "warnings": warnings}
    if warnings:
        # A failing health check may mean the parser is broken. Keep every raw
        # page so the affected snapshots can be re-parsed once it's fixed.
        log.warning("keeping all raw pages because the health check found problems")
    else:
        freed = delete_raw_pages(cfg, state, keep=cfg.keep_raw_snapshots)
        status["raw_pages_deleted_mb"] = round(sum(freed.values()) / 1e6)
    _write_status(cfg, status)
    if warnings:
        for w in warnings:
            log.warning("health check: %s", w)
        notify("PakWheels scraper: check the data", f"{new_ads:,} new ads. " + "; ".join(warnings))
        return 2
    log.info("health check passed: %d new ads, %d in total", new_ads, len(listings))
    notify("PakWheels scraper: done", f"{new_ads:,} new ads ({len(listings):,} in total)")
    return 0
