"""Fetcher + parse pipeline, tested end-to-end WITHOUT the network.

`FakeClient` stands in for the real HTTP client: it answers each URL with a
saved fixture page (or a 404). The real Fetcher, StateDB and pipeline code
run unchanged on top of it. This is called "dependency injection": the
Fetcher accepts any object with a `.get(url)` method.
"""

from dataclasses import dataclass, replace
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
from scraper.pipeline import COLUMNS, build_dataset, write_outputs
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
}


@pytest.fixture
def cfg(tmp_path):
    # Same config as production, but everything written to a temp folder, an
    # "equal" split so a cap of 2 gives one private + one dealer ad, and
    # featured ads allowed (most of our fixture ads happen to be featured).
    return replace(load_config(), data_dir=tmp_path / "data", log_dir=tmp_path / "logs",
                   report_dir=tmp_path / "reports", seller_split="equal", skip_featured=False)


def test_skip_featured_picks_first_regular_ad(cfg):
    cfg = replace(cfg, skip_featured=True)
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
    assert summary == {"search/done": 3, "listing/done": 2}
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


def test_quality_flags():
    df = pd.DataFrame({
        "snapshot_id": ["s"] * 4, "make": ["Suzuki"] * 4, "model": ["Mehran"] * 4,
        "model_year": pd.array([2015, 2015, 2031, 2010], dtype="Int64"),
        "mileage_km": pd.array([80_000, 80_000, 50, None], dtype="Int64"),
        "price_pkr": pd.array([900_000, 900_000, 100_000, 1_000_000], dtype="Int64"),
        "city": ["Lahore"] * 4,
        "jsonld_found": [True, True, True, False],
        "scraped_at": pd.Timestamp("2026-11-08", tz="UTC"),
    })
    flags = add_quality_flags(df, {})["quality_flags"].tolist()
    assert flags[0] == flags[1] == "possible_repost"
    assert set(flags[2].split(";")) == {"price_below_min", "mileage_below_min", "year_in_future"}
    assert flags[3] == "no_jsonld"          # missing mileage alone is not flagged
