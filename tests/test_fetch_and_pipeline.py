"""Fetcher + parse pipeline, tested end-to-end WITHOUT the network.

`FakeClient` stands in for the real HTTP client: it answers each URL with a
saved fixture page (or a 404). The real Fetcher, StateDB and pipeline code
run unchanged on top of it. This is called "dependency injection": the
Fetcher accepts any object with a `.get(url)` method.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

import pandas as pd
import pytest

from scraper.config import ModelTarget, load_config
from scraper.fetch import (
    AlreadyRunningError,
    Fetcher,
    allocate_quota,
    new_snapshot_id,
    search_url,
    single_instance_lock,
)
from scraper.pipeline import COLUMNS, NEW_PRICE_COLUMNS, build_dataset, build_new_prices, write_outputs
from scraper.quality import add_quality_flags, write_report
from scraper.state import StateDB
from tests.conftest import load_fixture

BASE = "https://www.pakwheels.com"
COROLLA = ModelTarget("toyota", "corolla", "Toyota Corolla")


# ---------------------------------------------------------------- helpers ----

def test_search_url():
    assert search_url(BASE, COROLLA) == f"{BASE}/used-cars/search/-/mk_toyota/md_corolla/"
    assert search_url(BASE, COROLLA, "lahore", "dealer") == f"{BASE}/used-cars/search/-/mk_toyota/md_corolla/ct_lahore/seller_2/"


def test_single_instance_lock(tmp_path):
    lock = tmp_path / "fetch.lock"
    with single_instance_lock(lock):
        with pytest.raises(AlreadyRunningError):
            with single_instance_lock(lock):
                pass
    with single_instance_lock(lock):      # released after the first block ends
        pass


def test_snapshot_id_format():
    assert new_snapshot_id(datetime(2026, 11, 8, 16, 50, 12, tzinfo=timezone.utc)) == "20261108T165012Z"


@pytest.mark.parametrize("cap, counts, mode, expected", [
    (300, {"private": 8550, "dealer": 808}, "proportional", {"private": 274, "dealer": 26}),
    (300, {"private": 5353, "dealer": 69}, "proportional", {"private": 296, "dealer": 4}),
    (300, {"private": 100, "dealer": 10}, "proportional", {"private": 100, "dealer": 10}),  # fewer ads than cap
    (300, {"private": 8550, "dealer": 808}, "equal", {"private": 150, "dealer": 150}),
    (300, {"private": 8550, "dealer": 808}, "private_only", {"private": 300, "dealer": 0}),
    (5, {}, "proportional", {"private": 3, "dealer": 2}),                                  # counts unknown -> equal
])
def test_allocate_quota(cap, counts, mode, expected):
    assert allocate_quota(cap, counts, mode) == expected


# ------------------------------------------------------------ fake client ----

@dataclass
class FakeResponse:
    status_code: int
    content: bytes
    url: str
    headers: dict = field(default_factory=dict)


class FakeClient:
    """Serves fixture pages by URL; anything unknown is a 404."""

    def __init__(self, pages: dict[str, str]):
        self.pages = pages
        self.requests_made = 0
        self.urls_requested: list[str] = []

    def get(self, url):
        self.requests_made += 1
        self.urls_requested.append(url)
        name = self.pages.get(url)
        if name is None:
            return FakeResponse(404, b"not found", url)
        return FakeResponse(200, load_fixture(name), url)


PAGES = {
    f"{BASE}/used-cars/search/-/mk_toyota/md_corolla/": "search_corolla_p1",
    f"{BASE}/used-cars/search/-/mk_toyota/md_corolla/seller_1/": "search_corolla_p1",
    f"{BASE}/used-cars/search/-/mk_toyota/md_corolla/seller_2/": "search_corolla_dealers_p1",
    f"{BASE}/used-cars/toyota-corolla-2018-for-sale-in-karachi-12219231": "ad_individual_corolla_12219231",
    f"{BASE}/used-cars/toyota-corolla-2005-for-sale-in-islamabad-12095027": "ad_dealer_corolla_12095027",
    f"{BASE}/new-cars/pricelist/toyota": "pricelist_toyota",
}


@pytest.fixture
def cfg(tmp_path):
    # Same config as production, but everything written to a temp folder, an
    # "equal" split so a cap of 2 gives one private + one dealer ad, and
    # featured ads allowed (most of our fixture ads happen to be featured).
    return replace(load_config(), data_dir=tmp_path / "data", log_dir=tmp_path / "logs",
                   report_dir=tmp_path / "reports", seller_split="equal", skip_featured=False)


def test_backfill_fills_dealer_shortfall_with_private(cfg):
    import json
    cfg = replace(cfg, skip_featured=True, backfill_shortfall=True)
    state = run_fetch(cfg, FakeClient(PAGES))           # cap 2 -> quota 1 private + 1 dealer
    rows = state.rows("20261108T100000Z", kind="listing", status=None)
    # Dealer page is 100% featured -> 0 dealer ads, so the top-up takes a 2nd private ad.
    assert len(rows) == 2
    assert {json.loads(r["meta"])["seller_type"] for r in rows} == {"private"}
    # The two are the first two REGULAR cards on the private page, in page order.
    assert rows[0]["url"].endswith("-12228659")


def test_skip_featured_picks_first_regular_ad(cfg):
    cfg = replace(cfg, skip_featured=True, backfill_shortfall=False)
    pages = {**PAGES, f"{BASE}/used-cars/toyota-corolla-2006-for-sale-in-jhelum-12228659": "ad_nonfeatured_corolla_12228659"}
    state = run_fetch(cfg, FakeClient(pages))
    queued = [r["url"] for r in state.rows("20261108T100000Z", kind="listing", status=None)]
    # The first 12 cards on the page are featured; the first regular one is 12228659.
    # The dealer page is 100% featured, so no dealer ad is queued.
    assert queued == [f"{BASE}/used-cars/toyota-corolla-2006-for-sale-in-jhelum-12228659"]


def test_search_stops_after_empty_pages(cfg):
    cfg = replace(cfg, skip_featured=True, max_empty_pages=3)
    dealer = f"{BASE}/used-cars/search/-/mk_toyota/md_corolla/seller_2/"
    # Every dealer page is all-featured -> each page adds nothing.
    pages = {**PAGES, **{f"{dealer}?page={n}": "search_corolla_dealers_p1" for n in range(2, 10)}}
    client = FakeClient(pages)
    run_fetch(cfg, client)
    dealer_requests = [u for u in client.urls_requested if "/seller_2/" in u]
    assert len(dealer_requests) <= 3       # gave up instead of walking 20 pages


def run_fetch(cfg, client, snapshot="20261108T100000Z"):
    state = StateDB(cfg.state_db)
    Fetcher(cfg, snapshot, state, client=client).run([COROLLA], cap=2)
    return state


# ------------------------------------------------------------------ tests ----

def test_fetch_queues_and_saves_pages(cfg):
    client = FakeClient(PAGES)
    state = run_fetch(cfg, client)
    summary = state.summary("20261108T100000Z")
    assert summary == {"search/done": 3, "listing/done": 2, "pricelist/done": 1}
    raw = cfg.raw_dir / "20261108T100000Z"
    assert (raw / "listings" / "12219231.html.gz").exists()
    assert (raw / "search" / "toyota_corolla_dealer_p1.html.gz").exists()


def test_resume_makes_no_new_requests(cfg):
    run_fetch(cfg, FakeClient(PAGES)).close()
    second = FakeClient(PAGES)
    run_fetch(cfg, second)
    assert second.requests_made == 0          # everything came from disk


def test_failed_pages_are_recorded_not_fatal(cfg):
    pages = {k: v for k, v in PAGES.items() if "12095027" not in k}   # dealer ad -> 404
    state = run_fetch(cfg, FakeClient(pages))
    failed = state.rows("20261108T100000Z", kind="listing", status="failed")
    assert len(failed) == 1 and failed[0]["http_code"] == 404


def test_pipeline_end_to_end(cfg):
    state = run_fetch(cfg, FakeClient(PAGES))
    df = build_dataset(cfg, state)
    assert list(df.columns) == COLUMNS
    assert len(df) == 2
    row = df.set_index("listing_id").loc["12219231"]
    assert row["seller_type"] == "private"
    assert row["price_pkr"] == 3_750_000 and pd.isna(row["price_flag"])
    assert row["search_updated_raw"] == "Updated 5 minutes ago"
    assert row["search_label"] == "Toyota Corolla"
    # In this fake, the "private" page is really the unfiltered page, which
    # also shows dealer ad 12095027 as a featured card. Seen under BOTH
    # filters -> seller_type is left missing rather than guessed.
    assert pd.isna(df.set_index("listing_id").loc["12095027", "seller_type"])
    assert df["price_pkr"].dtype == "Int64"

    parquet, csv = write_outputs(cfg, df)
    back = pd.read_parquet(parquet)
    assert len(back) == 2 and back["model_year"].dtype == "Int64"

    report = write_report(df, cfg.report_dir / "quality_report.md", cfg.quality)
    text = report.read_text()
    assert "Rows per source and model" in text and "% missing" in text


def test_prune_removes_only_pending_rows_of_dropped_models(cfg):
    state = run_fetch(cfg, FakeClient(PAGES))            # 2 corolla listings, both 'done'
    snap = "20261108T100000Z"
    state.add_url(snap, f"{BASE}/used-cars/suzuki-mehran-x-1", "listing", {"scope": "suzuki/mehran"})
    state.add_url(snap, f"{BASE}/used-cars/toyota-corolla-x-2", "listing", {"scope": "toyota/corolla"})
    keep = {"toyota/corolla"}
    assert state.prune_pending(snap, keep, dry_run=True) == {"suzuki/mehran": 1}
    assert len(state.rows(snap, kind="listing", status=None)) == 4        # dry run changed nothing
    assert state.prune_pending(snap, keep) == {"suzuki/mehran": 1}
    remaining = state.rows(snap, kind="listing", status=None)
    assert len(remaining) == 3 and not any("mehran" in r["url"] for r in remaining)
    # A dropped model's DOWNLOADED rows are kept, even if not in `keep`.
    assert state.prune_pending(snap, set()) == {"toyota/corolla": 1}     # only the pending one
    assert len(state.rows(snap, kind="listing", status="done")) == 2


def test_adaptive_throttle(cfg, monkeypatch):
    """429/5xx double the pause multiplier (max 8x); normal responses shrink it."""
    from scraper.fetch import PoliteClient
    monkeypatch.setattr("scraper.fetch.time.sleep", lambda s: None)       # don't actually wait
    client = PoliteClient(replace(cfg, max_consecutive_blocks=99))
    codes = iter([500, 500, 200, 429, 200, 500, 500, 500, 500, 200])

    def fake_get(url, timeout):
        return FakeResponse(next(codes), b"", url)
    client.session.get = fake_get          # real client, fake network

    client.get("u1")                      # 500, 500, then 200
    assert client.slowdown == pytest.approx(4 * 0.9)
    client.get("u2")                      # 429 (retry), then 200
    assert client.slowdown == pytest.approx(min(4 * 0.9 * 2, 8) * 0.9)
    client.get("u3")                      # 500 x3 = retries exhausted, then capped
    assert client.slowdown == 8.0


def test_quality_flags():
    t = lambda d: pd.Timestamp(f"2026-11-{d:02d}", tz="UTC")
    df = pd.DataFrame({
        "listing_id": ["a", "b", "c", "d", "a", "e", "f"],
        "snapshot_id": ["s1", "s2", "s1", "s1", "s2", "s1", "s1"],
        "make": ["Suzuki"] * 7, "model": ["Mehran"] * 7, "variant": ["VX"] * 7,
        "model_year": pd.array([2015, 2015, 2031, None, 2015, 2010, 2010], dtype="Int64"),
        "mileage_km": pd.array([80_000, 80_000, 50, 70_000, 80_000, 1, 1], dtype="Int64"),
        "price_pkr": pd.array([900_000, 850_000, 100_000, 1_000_000, 880_000, 700_000, 650_000], dtype="Int64"),
        "color": ["White"] * 7, "registered_city": ["Lahore"] * 7, "city": ["Lahore"] * 7,
        "scraped_at": [t(1), t(8), t(1), t(1), t(8), t(1), t(1)],
    })
    out = add_quality_flags(df, {})
    flags, repost_of = out["quality_flags"].tolist(), out["repost_of"].tolist()
    # b is the same car as a, re-listed a week later at a lower price.
    assert flags[1] == "possible_repost" and repost_of[1] == "a"
    assert pd.isna(flags[0]) and pd.isna(repost_of[0])      # the first one seen is the original
    assert pd.isna(repost_of[4])                           # same ad id in a later snapshot: not a repost
    assert set(flags[2].split(";")) == {"price_below_min", "mileage_below_min", "year_in_future"}
    assert flags[3] == "missing_core_fields"
    assert pd.isna(repost_of[5]) and pd.isna(repost_of[6])  # "1 km" placeholders never match


def test_new_prices_only_skips_used_listings(cfg):
    client = FakeClient(PAGES)
    state = StateDB(cfg.state_db)
    Fetcher(cfg, "20261108T100000Z", state, client=client).run([COROLLA], cap=2, used=False)
    assert client.urls_requested == [f"{BASE}/new-cars/pricelist/toyota"]


def test_build_new_prices(cfg):
    state = run_fetch(cfg, FakeClient(PAGES))
    df = build_new_prices(cfg, state)
    assert list(df.columns) == NEW_PRICE_COLUMNS
    assert len(df) == 35
    tracked = df[df["in_config"]]
    # 7 of the page's 9 Toyota models are in config.yaml; Hiace and Coaster
    # (vans/buses) are kept but marked in_config=False.
    assert len(set(tracked["search_label"])) == 7 and len(tracked) == 30
    assert not df.loc[df["model_slug"].isin(["hiace", "coaster"]), "in_config"].any()
    assert tracked.loc[tracked["model_slug"] == "corolla", "search_label"].eq("Toyota Corolla").all()
    assert df["price_pkr"].dtype == "Int64"
    parquet, _ = write_outputs(cfg, df, name="new_prices")
    assert parquet.name == "new_prices.parquet" and len(pd.read_parquet(parquet)) == 35


def test_old_state_db_is_migrated(tmp_path):
    """A database made before 'pricelist' existed is upgraded without losing rows."""
    import sqlite3
    path = tmp_path / "state.sqlite"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE fetch_state (snapshot_id TEXT NOT NULL, url TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('search', 'listing')),
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'failed')),
            http_code INTEGER, fetched_at TEXT, file_path TEXT, final_url TEXT,
            attempts INTEGER NOT NULL DEFAULT 0, error TEXT, meta TEXT,
            PRIMARY KEY (snapshot_id, url));
        INSERT INTO fetch_state (snapshot_id, url, kind, status) VALUES ('s', 'u1', 'listing', 'done');
    """)
    old.commit()
    old.close()
    state = StateDB(path)
    assert state.get("s", "u1")["status"] == "done"                 # old row kept
    assert state.add_url("s", "u2", "pricelist") is True              # new kind allowed
