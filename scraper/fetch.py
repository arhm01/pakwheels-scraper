"""Stage 1: download raw pages to disk. No parsing of car data happens here.

Flow for one snapshot:

  for each model (and city, if configured):
      1. fetch the UNFILTERED search page 1  -> read private/dealer counts
      2. split the per-model cap between private sellers and dealers
      3. walk the seller_1 (private) pages, then seller_2 (dealer) pages,
         queueing listing URLs in the state table until each quota is met
  then:
      4. download every queued listing page

Every downloaded page is saved gzip-compressed under
    data/raw/pakwheels/<snapshot_id>/{search,listings}/...
and recorded in the SQLite state table, so the run can be resumed and the
parse stage can be re-run any number of times without touching the network.
"""

from __future__ import annotations

import fcntl
import gzip
import logging
import os
import random
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import requests

from scraper.config import Config, ModelTarget
from scraper.parse_search import SearchPage, listing_id_from_url, parse_search_page
from scraper.state import StateDB

log = logging.getLogger("scraper.fetch")

# PakWheels' URL segment for each seller type (found in recon).
SELLER_SEGMENT = {"private": "seller_1", "dealer": "seller_2"}

# Upper bound for the adaptive throttle: at most 8x the configured pause.
MAX_SLOWDOWN = 8.0


class BlockedError(RuntimeError):
    """Raised when the site keeps answering 403/429: we stop instead of hammering."""


class AlreadyRunningError(RuntimeError):
    """Raised when another fetch process already holds the lock."""


@contextmanager
def single_instance_lock(path: Path):
    """Allow only ONE fetch process at a time.

    Two fetchers on the same snapshot double the request rate on the website
    and race on the quota counters (each counts only its own additions, so
    together they over-fill the queue). This happened once during Phase 2.

    fcntl.flock is an OS-level lock: if the process crashes or is killed, the
    OS releases it automatically, so there is never a stale lock to delete.
    (fcntl is macOS/Linux only; on Windows this would need msvcrt.locking.)
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)   # NB = fail instead of waiting
    except BlockingIOError:
        handle.close()
        raise AlreadyRunningError(f"another fetch is already running (lock: {path})") from None
    try:
        handle.write(str(os.getpid()))
        handle.flush()
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


# ---------------------------------------------------------------------------
# Small pure helpers (unit-tested in tests/test_fetch_helpers.py)
# ---------------------------------------------------------------------------

def new_snapshot_id(now: datetime | None = None) -> str:
    """e.g. '20261108T165012Z'. Sortable, unique per second, UTC."""
    return (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")


def search_url(base_url: str, target: ModelTarget, city: str | None = None, seller: str | None = None) -> str:
    """Build a search URL from path-segment filters (pattern found in recon)."""
    parts = [f"mk_{target.make}", f"md_{target.model}"]
    if city:
        parts.append(f"ct_{city}")
    if seller:
        parts.append(SELLER_SEGMENT[seller])
    return f"{base_url}/used-cars/search/-/" + "/".join(parts) + "/"


def allocate_quota(cap: int, counts: dict[str, int | None], mode: str) -> dict[str, int]:
    """Split the per-model cap between private sellers and dealers.

    proportional: mirror the real market mix. Corolla has 8,550 private vs 808
    dealer ads, so a 300 cap becomes 274 private + 26 dealer. Without this,
    walking both lists equally would make dealers ~50% of our data instead of ~9%.
    """
    private, dealer = counts.get("private"), counts.get("dealer")
    if mode == "private_only":
        quota = {"private": cap, "dealer": 0}
    elif mode == "equal" or private is None or dealer is None:
        if mode == "proportional":
            log.warning("seller counts unavailable; falling back to an equal split")
        quota = {"private": cap - cap // 2, "dealer": cap // 2}
    else:
        total = private + dealer
        p = round(cap * private / total) if total else 0
        quota = {"private": p, "dealer": cap - p if total else 0}
    # Never ask for more ads than exist.
    for k in quota:
        if counts.get(k) is not None:
            quota[k] = min(quota[k], counts[k])
    return quota


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------

class PoliteClient:
    """A requests.Session wrapper that waits between requests, retries
    transient errors with growing back-off, and stops if we're being blocked."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.session = requests.Session()       # reuses TCP connections = lighter on the server
        self.session.headers.update({
            "User-Agent": cfg.user_agent,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.8",
        })
        self._last_request = 0.0
        self._consecutive_blocks = 0
        self.requests_made = 0
        # Adaptive throttle ("AutoThrottle"): every pause is multiplied by this.
        # Trouble signals (429, 5xx, timeouts) double it, up to 8x; each normal
        # response shrinks it 10% back toward 1x. So we can run with short
        # delays but automatically back off when the site is under strain.
        self.slowdown = 1.0

    def _slow_down(self, reason: str) -> None:
        old = self.slowdown
        self.slowdown = min(self.slowdown * 2, MAX_SLOWDOWN)
        if self.slowdown != old:
            log.warning("slowing down (%s): pauses now x%.1f", reason, self.slowdown)

    def _recover(self) -> None:
        self.slowdown = max(1.0, self.slowdown * 0.9)

    def _wait_politely(self) -> None:
        delay = random.uniform(self.cfg.delay_min, self.cfg.delay_max) * self.slowdown
        elapsed = time.monotonic() - self._last_request
        if elapsed < delay:
            time.sleep(delay - elapsed)

    def get(self, url: str) -> requests.Response:
        last_error: Exception | None = None
        for attempt in range(1, self.cfg.max_retries + 1):
            self._wait_politely()
            self._last_request = time.monotonic()
            self.requests_made += 1
            try:
                resp = self.session.get(url, timeout=self.cfg.timeout_seconds)
            except requests.RequestException as e:   # timeout, DNS, connection reset...
                last_error = e
                log.warning("attempt %d/%d failed for %s: %s", attempt, self.cfg.max_retries, url, e)
                self._slow_down("network error")
                time.sleep(self.cfg.delay_max * 2 ** attempt)
                continue

            if resp.status_code in (403, 429):
                self._consecutive_blocks += 1
                self._slow_down(f"HTTP {resp.status_code}")
                log.warning("HTTP %d (%d in a row) for %s", resp.status_code, self._consecutive_blocks, url)
                if self._consecutive_blocks >= self.cfg.max_consecutive_blocks:
                    raise BlockedError(f"{self._consecutive_blocks} consecutive 403/429 responses; stopping")
                if resp.status_code == 429:                       # "slow down": wait and retry
                    retry_after = resp.headers.get("Retry-After", "")
                    time.sleep(int(retry_after) if retry_after.isdigit() else 60)
                    continue
                return resp                                       # 403: don't retry this URL
            self._consecutive_blocks = 0

            if resp.status_code >= 500:                           # server trouble: retry later
                log.warning("HTTP %d for %s (attempt %d)", resp.status_code, url, attempt)
                self._slow_down(f"HTTP {resp.status_code}")
                time.sleep(self.cfg.delay_max * 2 ** attempt)
                continue
            self._recover()
            return resp                                           # 2xx, 3xx-followed, or 404
        if last_error:
            raise last_error
        return resp


# ---------------------------------------------------------------------------
# The fetcher
# ---------------------------------------------------------------------------

class Fetcher:
    def __init__(self, cfg: Config, snapshot_id: str, state: StateDB, client: PoliteClient | None = None):
        self.cfg = cfg
        self.snapshot_id = snapshot_id
        self.state = state
        self.client = client or PoliteClient(cfg)
        self.snapshot_dir = cfg.raw_dir / snapshot_id
        self.stats = Counter()
        # only_new_ads: ids downloaded in EARLIER snapshots are skipped during
        # discovery, so a weekly run collects only ads we don't have yet.
        self.seen_before: set[str] = (
            state.listing_ids_downloaded(exclude_snapshot=snapshot_id) if cfg.only_new_ads else set())

    # --- storage -----------------------------------------------------------
    def _save(self, relative_name: str, content: bytes) -> str:
        """Write gzip-compressed bytes. We store the exact bytes the server sent
        (not decoded text), so nothing is lost or re-encoded. Returns the path
        relative to the data dir, which keeps the state DB portable."""
        path = self.snapshot_dir / relative_name
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wb") as f:
            f.write(content)
        return str(path.relative_to(self.cfg.data_dir))

    def _read(self, file_path: str) -> bytes:
        with gzip.open(self.cfg.data_dir / file_path, "rb") as f:
            return f.read()

    def get_page(self, url: str, kind: str, file_name: str, meta: dict) -> bytes | None:
        """Return page bytes: from disk if this snapshot already has it,
        otherwise download, save, and record it. None if the download failed."""
        self.state.add_url(self.snapshot_id, url, kind, meta)
        row = self.state.get(self.snapshot_id, url)
        if row["status"] == "done":
            if not (self.cfg.data_dir / row["file_path"]).exists():
                raise RuntimeError(f"snapshot {self.snapshot_id}: its raw pages were deleted "
                                   "(keep_raw_snapshots), so it can't be resumed. Start a new snapshot.")
            self.stats[f"{kind}_from_disk"] += 1
            return self._read(row["file_path"])

        try:
            resp = self.client.get(url)
        except requests.RequestException as e:
            self.state.mark_failed(self.snapshot_id, url, None, repr(e))
            self.stats[f"{kind}_failed"] += 1
            return None

        if resp.status_code != 200:
            self.state.mark_failed(self.snapshot_id, url, resp.status_code, f"HTTP {resp.status_code}")
            self.stats[f"{kind}_failed"] += 1
            return None

        path = self._save(file_name, resp.content)
        self.state.mark_done(self.snapshot_id, url, resp.status_code, path, resp.url)
        self.stats[f"{kind}_fetched"] += 1
        return resp.content

    # --- discovery ---------------------------------------------------------
    def discover(self, target: ModelTarget, city: str | None, cap: int) -> None:
        scope = f"{target.make}/{target.model}" + (f"/{city}" if city else "")
        tag = f"{target.make}_{target.model}" + (f"_{city}" if city else "")
        base_meta = {"scope": scope, "make": target.make, "model": target.model,
                     "label": target.label, "city_filter": city}

        # 1. Unfiltered page 1, only to read how many private vs dealer ads exist.
        first_url = search_url(self.cfg.base_url, target, city)
        html = self.get_page(first_url, "search", f"search/{tag}_all_p1.html.gz",
                             {**base_meta, "seller_type": None, "page": 1})
        if html is None:
            log.error("[%s] could not load the first search page; skipping (check the slug in config.yaml)", scope)
            return
        counts = parse_search_page(html).seller_counts
        quota = allocate_quota(cap, counts, self.cfg.seller_split)
        log.info("[%s] available %s -> quota %s", scope, counts, quota)

        # 2. Walk each seller type's result pages until its quota is filled.
        walk = dict(target=target, city=city, scope=scope, tag=tag, base_meta=base_meta)
        got = {seller_type: self._walk(seller_type=seller_type, wanted=wanted, **walk)
               for seller_type, wanted in quota.items()}

        # 3. Top-up: if one seller type ran dry (dealer pages are ~85% featured,
        #    so dealer quotas often can't be met), fill the gap with more ads of
        #    the other type so the model still reaches the cap. This trades a
        #    slightly off private/dealer mix for a full sample; seller_type is
        #    recorded on every row, so analysis can still re-weight.
        short = cap - sum(got.values())
        if self.cfg.backfill_shortfall and short > 0:
            for seller_type in ("private", "dealer"):
                if short <= 0:
                    break
                target_n = got[seller_type] + short
                if counts.get(seller_type) is not None:
                    target_n = min(target_n, counts[seller_type])   # can't take more than exist
                if target_n <= got[seller_type]:
                    continue
                log.info("[%s] topping up %s by %d to cover the shortfall", scope, seller_type, target_n - got[seller_type])
                new_total = self._walk(seller_type=seller_type, wanted=target_n, **walk)
                short -= new_total - got[seller_type]
                got[seller_type] = new_total
        log.info("[%s] total queued: %d/%d %s", scope, sum(got.values()), cap, got)

    def _walk(self, target: ModelTarget, city: str | None, scope: str, tag: str,
              base_meta: dict, seller_type: str, wanted: int) -> int:
        """Walk one seller type's result pages, queueing regular (non-featured)
        ads until `wanted` are queued for this scope. Returns how many are queued.

        Safe to call again with a bigger `wanted` (that's how the top-up works):
        pages already downloaded are read from disk, already-queued ads aren't
        counted twice, and only the extra pages hit the network."""
        have = self.state.count_listings(self.snapshot_id, scope, seller_type)  # >0 when resuming
        url, page_no = search_url(self.cfg.base_url, target, city, seller_type), 1
        # "Empty page" = no usable ad we haven't already seen earlier in THIS
        # walk. A resumed run re-walks from page 1 (reading pages from disk),
        # so this works the same whether we're resuming or starting fresh.
        seen_in_walk: set[str] = set()
        empty_pages = 0
        while url and have < wanted and page_no <= self.cfg.max_pages_per_search:
            html = self.get_page(url, "search", f"search/{tag}_{seller_type}_p{page_no}.html.gz",
                                 {**base_meta, "seller_type": seller_type, "page": page_no})
            if html is None:
                break
            page: SearchPage = parse_search_page(html)
            if not page.cards:
                break
            new_in_walk = 0
            for card in page.cards:
                if have >= wanted:
                    break
                if self.cfg.skip_featured and card.is_featured:
                    self.stats["featured_skipped"] += 1
                    continue
                if card.listing_id in self.seen_before:
                    # Already collected in an earlier run: don't download it
                    # again and don't count it toward the cap. (Its current
                    # price is still recorded later, from this results page.)
                    self.stats["collected_before_skipped"] += 1
                    continue
                if card.listing_id not in seen_in_walk:
                    seen_in_walk.add(card.listing_id)
                    new_in_walk += 1
                meta = {**base_meta, "seller_type": seller_type, "listing_id": card.listing_id}
                # add_url returns False for ads already queued, so an ad
                # seen twice doesn't eat the quota twice.
                if self.state.add_url(self.snapshot_id, card.url, "listing", meta):
                    have += 1
            empty_pages = 0 if new_in_walk else empty_pages + 1
            if empty_pages >= self.cfg.max_empty_pages:
                log.info("[%s] %s: %d pages in a row added nothing; stopping this search",
                         scope, seller_type, empty_pages)
                break
            url, page_no = page.next_page_url, page_no + 1
        log.info("[%s] %s: queued %d/%d listings", scope, seller_type, have, wanted)
        return have

    # --- listing download ----------------------------------------------------
    def fetch_listings(self) -> None:
        todo = self.state.to_fetch(self.snapshot_id, "listing", self.cfg.max_retries)
        log.info("downloading %d listing pages", len(todo))
        for i, row in enumerate(todo, 1):
            listing_id = listing_id_from_url(row["url"])
            self.get_page(row["url"], "listing", f"listings/{listing_id}.html.gz", {})
            if i % 25 == 0 or i == len(todo):
                log.info("listings: %d/%d done (%d requests so far)", i, len(todo), self.client.requests_made)

    # --- whole run ---------------------------------------------------------
    # --- new-car prices ----------------------------------------------------
    def fetch_pricelists(self, targets: list[ModelTarget]) -> None:
        """One pricelist page per brand (e.g. /new-cars/pricelist/toyota).

        Cheap (~16 requests for 30 models) and stored in the same snapshot as
        the used listings, so new and used prices carry the same date.
        """
        makes = list(dict.fromkeys(t.make for t in targets))   # unique, in config order
        for make in makes:
            url = f"{self.cfg.base_url}/new-cars/pricelist/{make}"
            if self.get_page(url, "pricelist", f"pricelist/{make}.html.gz", {"make": make}) is None:
                log.warning("[%s] pricelist page failed; new prices for this brand will be missing", make)
        log.info("pricelists: %d brands", len(makes))

    def run(self, targets: list[ModelTarget], cap: int, used: bool = True) -> Counter:
        """used=False -> only the new-car pricelists (`fetch --new-prices-only`)."""
        resumed = not self.state.start_snapshot(self.snapshot_id, {
            "cap_per_model": cap, "models": [asdict(t) for t in targets],
            "cities": self.cfg.cities, "seller_split": self.cfg.seller_split,
        })
        log.info("%s snapshot %s", "RESUMING" if resumed else "starting", self.snapshot_id)
        if self.cfg.only_new_ads:
            log.info("only_new_ads: skipping %d ads already collected in earlier snapshots",
                     len(self.seen_before))
        try:
            self.fetch_pricelists(targets)
            if used:
                for target in targets:
                    for city in (self.cfg.cities or [None]):
                        self.discover(target, city, cap)
                self.fetch_listings()
                self.state.finish_snapshot(self.snapshot_id)
        except BlockedError as e:
            log.error("%s. Progress is saved; resume later with --snapshot-id %s", e, self.snapshot_id)
        except KeyboardInterrupt:
            log.warning("interrupted. Resume with --snapshot-id %s", self.snapshot_id)
        finally:
            log.info("run stats: %s | requests made: %d", dict(self.stats), self.client.requests_made)
            log.info("state table: %s", self.state.summary(self.snapshot_id))
        return self.stats
