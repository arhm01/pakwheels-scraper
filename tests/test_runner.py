"""Weekly-run features: only-new-ads, price history, parse cache, the runner,
and the launchd job definition. All offline (FakeClient from the fetch tests)."""

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from scraper.config import load_config
from scraper.fetch import Fetcher
from scraper.pipeline import build_dataset, build_price_history
from scraper.runner import choose_snapshot, health_check, run_weekly
from scraper.schedule import build_plist
from scraper.state import StateDB
from tests.test_fetch_and_pipeline import BASE, COROLLA, PAGES, FakeClient

WEEK1, WEEK2 = "20261101T220000Z", "20261108T220000Z"


@pytest.fixture
def cfg(tmp_path):
    # Production config in a temp folder; private ads only (the fixture's
    # dealer page is 100% featured), featured ads skipped like in production.
    return replace(load_config(), data_dir=tmp_path / "data", log_dir=tmp_path / "logs",
                   report_dir=tmp_path / "reports", seller_split="private_only",
                   skip_featured=True, models=[COROLLA], max_listings_per_model=2)


def fetch(cfg, snapshot, pages=PAGES):
    state = StateDB(cfg.state_db)
    Fetcher(cfg, snapshot, state, client=FakeClient(pages)).run([COROLLA], cap=2)
    return state


def queued(state, snapshot):
    return [r["url"] for r in state.rows(snapshot, kind="listing", status=None)]


# ------------------------------------------------------------ only_new_ads ----

def test_second_run_collects_only_new_ads(cfg):
    state = fetch(cfg, WEEK1)
    week1 = queued(state, WEEK1)
    state.conn.execute("UPDATE fetch_state SET status='done', file_path='x' WHERE kind='listing'")
    state.conn.commit()                                   # pretend week 1's ads were downloaded
    state = fetch(cfg, WEEK2)
    week2 = queued(state, WEEK2)
    assert len(week1) == 2 and len(week2) == 2
    assert not set(week1) & set(week2)                    # nothing collected twice


def test_snapshot_mode_collects_the_same_ads_again(cfg):
    cfg = replace(cfg, only_new_ads=False)
    state = fetch(cfg, WEEK1)
    state.conn.execute("UPDATE fetch_state SET status='done', file_path='x' WHERE kind='listing'")
    state.conn.commit()
    state = fetch(cfg, WEEK2)
    assert queued(state, WEEK1) == queued(state, WEEK2)


# ----------------------------------------------------------- price history ----

def test_price_history_tracks_old_ads_from_later_results_pages(cfg):
    cfg = replace(cfg, skip_featured=False, seller_split="equal")
    state = fetch(cfg, WEEK1)                              # downloads ads 12219231 + 12095027
    fetch(cfg, WEEK2)                                      # results pages show them again
    listings = build_dataset(cfg, state)
    assert set(listings["snapshot_id"]) == {WEEK1}         # each ad downloaded once
    hist = build_price_history(cfg, state, listings)
    ad = hist[hist["listing_id"] == "12219231"]
    assert set(zip(ad["snapshot_id"], ad["observed_via"])) == {
        (WEEK1, "ad_page"), (WEEK1, "search_card"), (WEEK2, "search_card")}
    assert ad["price_pkr"].eq(3_750_000).all()


# ------------------------------------------------------------- parse cache ----

def test_parse_cache_is_used_and_invalidated(cfg, monkeypatch):
    cfg = replace(cfg, skip_featured=False, seller_split="equal")
    state = fetch(cfg, WEEK1)
    first = build_dataset(cfg, state)

    def boom(*a, **k):
        raise AssertionError("re-parsed although the cache was valid")
    monkeypatch.setattr("scraper.pipeline._parse_listings", boom)
    pd.testing.assert_frame_equal(build_dataset(cfg, state), first)    # served from cache

    # The snapshot gains a page (e.g. a resumed run) -> cache is stale -> re-parse.
    state.add_url(WEEK1, f"{BASE}/used-cars/x-1", "listing", {})
    state.mark_done(WEEK1, f"{BASE}/used-cars/x-1", 200, "raw/x.html.gz", "")
    with pytest.raises(AssertionError, match="re-parsed"):
        build_dataset(cfg, state)


# ------------------------------------------------------------------ runner ----

def test_choose_snapshot(cfg):
    state = StateDB(cfg.state_db)
    now = datetime(2026, 11, 8, 22, 0, tzinfo=timezone.utc)
    assert choose_snapshot(cfg, state, now) == ("20261108T220000Z", False)       # nothing yet
    state.start_snapshot("20261108T100000Z", {})                                  # unfinished, 12 h old
    # start_snapshot stamps the real clock; pin it to the fixture's timeline so
    # the test doesn't depend on the day it runs.
    state.conn.execute("UPDATE snapshots SET started_at = ? WHERE snapshot_id = ?",
                       ("2026-11-08T10:00:00+00:00", "20261108T100000Z"))
    state.conn.commit()
    assert choose_snapshot(cfg, state, now) == ("20261108T100000Z", True)
    later = now + timedelta(days=7)                                               # a week later: too old
    assert choose_snapshot(cfg, state, later) == ("20261115T220000Z", False)


def test_health_check(cfg):
    state = StateDB(cfg.state_db)
    ok = pd.DataFrame({"snapshot_id": ["s"] * 20, "make": ["Toyota"] * 20, "model": ["Corolla"] * 20,
                       "model_year": [2020] * 20, "mileage_km": [50_000] * 20,
                       "price_pkr": [5_000_000] * 20, "price_flag": [None] * 20})
    assert health_check(state, "s", ok) == []
    broken = ok.assign(make=None)                         # e.g. the site changed its HTML
    assert any("missing make/model" in w for w in health_check(state, "s", broken))
    assert health_check(state, "other", ok) == ["no new ads were collected in this run"]


def test_run_weekly_end_to_end(cfg, monkeypatch):
    cfg = replace(cfg, skip_featured=False, seller_split="equal")
    monkeypatch.setattr("scraper.fetch.PoliteClient", lambda c: FakeClient(PAGES))
    notes = []
    monkeypatch.setattr("scraper.runner.notify", lambda title, msg: notes.append(title))
    state = StateDB(cfg.state_db)
    assert run_weekly(cfg, state) == 0
    status = json.loads((cfg.log_dir / "last_run.json").read_text())
    assert status["status"] == "ok" and status["new_ads"] == 2
    for name in ("listings", "price_history", "new_prices"):
        assert (cfg.processed_dir / f"{name}.parquet").exists()
    assert (cfg.report_dir / "quality_report.md").exists()
    assert notes == ["PakWheels scraper: done"]


def test_launchd_job_definition(cfg):
    plist = build_plist(cfg, "sun", 22, 0)
    assert plist["StartCalendarInterval"] == {"Weekday": 0, "Hour": 22, "Minute": 0}
    assert plist["ProgramArguments"][:2] == ["/usr/bin/caffeinate", "-i"]     # Mac stays awake
    assert plist["ProgramArguments"][-3:] == ["-m", "scraper", "run"]
    assert plist["RunAtLoad"] is False                    # installing must not start a 3-hour run


# ------------------------------------------------------- raw page cleanup ----

def two_weeks(cfg):
    cfg = replace(cfg, skip_featured=False, seller_split="equal", only_new_ads=False)
    state = fetch(cfg, WEEK1)
    fetch(cfg, WEEK2)
    return cfg, state


def raw_exists(cfg, snapshot, sub):
    return (cfg.raw_dir / snapshot / sub).exists()


def test_clean_raw_keeps_newest_and_the_data(cfg, monkeypatch):
    from scraper.pipeline import delete_raw_pages
    cfg, state = two_weeks(cfg)
    before = build_dataset(cfg, state)

    assert delete_raw_pages(cfg, state, keep=1, dry_run=True)          # dry run: report only
    assert raw_exists(cfg, WEEK1, "listings")

    freed = delete_raw_pages(cfg, state, keep=1)
    assert list(freed) == [WEEK1] and freed[WEEK1] > 0
    assert not raw_exists(cfg, WEEK1, "listings") and not raw_exists(cfg, WEEK1, "search")
    assert raw_exists(cfg, WEEK1, "pricelist")                        # tiny, always kept
    assert raw_exists(cfg, WEEK2, "listings")                         # newest kept

    # The data is still all there, even after the parser code "changes":
    # week 1 comes from its stored data, week 2 is re-parsed from raw pages.
    monkeypatch.setattr("scraper.pipeline._code_version", lambda: "parser-changed")
    pd.testing.assert_frame_equal(build_dataset(cfg, state), before)


def test_clean_raw_keep_zero_and_unfinished(cfg):
    from scraper.pipeline import delete_raw_pages
    cfg, state = two_weeks(cfg)
    state.conn.execute("UPDATE snapshots SET finished_at = NULL WHERE snapshot_id = ?", (WEEK2,))
    state.conn.commit()
    assert list(delete_raw_pages(cfg, state, keep=0)) == [WEEK1]       # unfinished WEEK2 never deleted
    assert raw_exists(cfg, WEEK2, "listings")


def test_cleaned_snapshot_cannot_be_resumed(cfg):
    from scraper.pipeline import delete_raw_pages
    cfg, state = two_weeks(cfg)
    delete_raw_pages(cfg, state, keep=1)
    with pytest.raises(RuntimeError, match="raw pages were deleted"):
        Fetcher(cfg, WEEK1, state, client=FakeClient(PAGES)).run([COROLLA], cap=2)


def test_run_keeps_raw_pages_when_health_check_fails(cfg, monkeypatch):
    cfg = replace(cfg, skip_featured=False, seller_split="equal", keep_raw_snapshots=0)
    monkeypatch.setattr("scraper.fetch.PoliteClient", lambda c: FakeClient(PAGES))
    monkeypatch.setattr("scraper.runner.notify", lambda *a: None)
    monkeypatch.setattr("scraper.runner.health_check", lambda *a: ["parser looks broken"])
    state = StateDB(cfg.state_db)
    assert run_weekly(cfg, state) == 2
    sid = state.snapshot_ids()[0]
    assert raw_exists(cfg, sid, "listings")                            # nothing deleted


def test_run_deletes_raw_pages_when_healthy(cfg, monkeypatch):
    cfg = replace(cfg, skip_featured=False, seller_split="equal", keep_raw_snapshots=0)
    monkeypatch.setattr("scraper.fetch.PoliteClient", lambda c: FakeClient(PAGES))
    monkeypatch.setattr("scraper.runner.notify", lambda *a: None)
    state = StateDB(cfg.state_db)
    assert run_weekly(cfg, state) == 0
    sid = state.snapshot_ids()[0]
    assert not raw_exists(cfg, sid, "listings")
    assert len(build_dataset(cfg, state)) == 2                         # data survives
