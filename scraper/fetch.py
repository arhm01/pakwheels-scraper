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
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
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

class AdaptiveLimiter:
    """How many requests may be in flight at once, tuned by the site's answers.

    AIMD, the scheme TCP uses: every `ramp_up_after` clean responses allow one
    more parallel request (up to `maximum`); any trouble signal (429, 5xx,
    timeout) halves the limit and pauses every thread for `cooldown` seconds.
    So the scraper runs as fast as the site is comfortable with and slows
    down by itself the moment it isn't. On top of that, `min_interval` is a
    hard floor between ANY two request starts, a ceiling on the rate no
    matter how high the concurrency climbs.

    This replaced a one-at-a-time client with a 1-2 s pause (~0.64 req/s,
    ~3.5 h per weekly run). PakWheels takes ~1 s to build each page, so
    most of that time was spent waiting; parallel requests overlap the waits.
    """

    def __init__(self, start: int, maximum: int, ramp_up_after: int, min_interval: float):
        self.limit = float(start)
        self.maximum = maximum
        self.ramp_up_after = ramp_up_after
        self.min_interval = min_interval
        self.in_flight = 0
        self._clean_streak = 0
        self._next_start = 0.0
        self._cooldown_until = 0.0
        self._cond = threading.Condition()

    def acquire(self) -> None:
        with self._cond:
            while self.in_flight >= int(self.limit):
                self._cond.wait()
            self.in_flight += 1
            start_at = max(time.monotonic(), self._next_start, self._cooldown_until)
            self._next_start = start_at + self.min_interval
        delay = start_at - time.monotonic()
        if delay > 0:
            time.sleep(delay)

    def release(self, ok: bool, cooldown: float = 0.0) -> None:
        with self._cond:
            self.in_flight -= 1
            if ok:
                self._clean_streak += 1
                if self._clean_streak >= self.ramp_up_after and self.limit < self.maximum:
                    self.limit += 1
                    self._clean_streak = 0
            else:
                self._clean_streak = 0
                new = max(1.0, self.limit / 2)
                if int(new) != int(self.limit):
                    log.warning("site under strain: parallel requests %d -> %d", int(self.limit), int(new))
                self.limit = new
                if cooldown:
                    self._cooldown_until = max(self._cooldown_until, time.monotonic() + cooldown)
            self._cond.notify_all()


def _is_challenge(resp: requests.Response) -> bool:
    """Cloudflare's "Just a moment..." bot check. It means we're being
    treated as a bot; it must count as a block, not as a normal page."""
    if resp.headers.get("cf-mitigated") == "challenge":
        return True
    return resp.status_code in (403, 503) and b"Just a moment" in resp.content[:5000]


class PoliteClient:
    """Thread-safe HTTP client: parallel but self-throttling (AdaptiveLimiter),
    retries transient errors with growing back-off, and stops the run if
    we're being blocked."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.limiter = AdaptiveLimiter(cfg.start_concurrency, cfg.max_concurrency,
                                       cfg.ramp_up_after, cfg.min_interval_seconds)
        self._local = threading.local()      # one requests.Session per thread (Sessions aren't thread-safe)
        self._lock = threading.Lock()
        self._consecutive_blocks = 0
        self.requests_made = 0

    @property
    def session(self) -> requests.Session:
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()        # reuses TCP connections = lighter on the server
            sess.headers.update({
                "User-Agent": self.cfg.user_agent,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.8",
            })
            self._local.session = sess
        return sess

    def _count_block(self, why: str, url: str) -> None:
        with self._lock:
            self._consecutive_blocks += 1
            n = self._consecutive_blocks
        log.warning("%s (%d in a row) for %s", why, n, url)
        if n >= self.cfg.max_consecutive_blocks:
            raise BlockedError(f"{n} block responses in a row (last: {why}); stopping")

    def get(self, url: str) -> requests.Response:
        last_error: Exception | None = None
        resp = None
        for attempt in range(1, self.cfg.max_retries + 1):
            self.limiter.acquire()
            ok, cooldown, retry = False, 0.0, False
            try:
                with self._lock:
                    self.requests_made += 1
                resp = self.session.get(url, timeout=self.cfg.timeout_seconds)
                if resp.status_code == 403 or _is_challenge(resp):
                    cooldown = 30.0
                    self._count_block("Cloudflare challenge" if _is_challenge(resp) else "HTTP 403", url)
                    return resp                                   # don't retry this URL
                if resp.status_code == 429:                       # "slow down": wait and retry
                    retry_after = resp.headers.get("Retry-After", "")
                    cooldown = float(retry_after) if retry_after.isdigit() else 60.0
                    self._count_block("HTTP 429", url)
                    retry = True
                elif resp.status_code >= 500:                     # server trouble: retry later
                    log.warning("HTTP %d for %s (attempt %d)", resp.status_code, url, attempt)
                    cooldown, retry = 5.0, True
                else:
                    ok = True
                    with self._lock:
                        self._consecutive_blocks = 0
                    return resp                                   # 2xx, 3xx-followed, or 404
            except requests.RequestException as e:                # timeout, DNS, connection reset...
                last_error = e
                log.warning("attempt %d/%d failed for %s: %s", attempt, self.cfg.max_retries, url, e)
                cooldown, retry = 5.0, True
            finally:
                self.limiter.release(ok, cooldown)
            if retry and attempt < self.cfg.max_retries:
                time.sleep(min(60.0, 2 * 2 ** attempt) + random.uniform(0, 1))
        if resp is None and last_error:
            raise last_error
        return resp


def run_parallel(items, fn, workers: int, label: str = "") -> None:
    """Call fn(item) for every item on a thread pool. The pool is only a work
    queue: the client's AdaptiveLimiter decides how many requests are really
    in flight.

    Errors behave as they did when everything ran one at a time: failed
    DOWNLOADS are already recorded in the state table by get_page and don't
    raise; anything that does raise (BlockedError, a bug, Ctrl+C) cancels the
    items not started yet and is re-raised, so the snapshot is never marked
    finished after a crash. Progress is in the state table, so it resumes."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fn, item): item for item in items}
        try:
            for fut in as_completed(futures):
                fut.result()
        except BaseException:
            for f in futures:
                f.cancel()
            if label:
                log.warning("%s stopped early; finished items are saved", label)
            raise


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
        self._stats_lock = threading.Lock()     # several threads update the counters
        # only_new_ads: ids downloaded in EARLIER snapshots are skipped during
        # discovery, so a weekly run collects only ads we don't have yet.
        self.seen_before: set[str] = (
            state.listing_ids_downloaded(exclude_snapshot=snapshot_id) if cfg.only_new_ads else set())

    def _count(self, key: str) -> None:
        with self._stats_lock:
            self.stats[key] += 1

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
            self._count(f"{kind}_from_disk")
            return self._read(row["file_path"])

        try:
            resp = self.client.get(url)
        except requests.RequestException as e:
            self.state.mark_failed(self.snapshot_id, url, None, repr(e))
            self._count(f"{kind}_failed")
            return None

        if resp.status_code != 200:
            self.state.mark_failed(self.snapshot_id, url, resp.status_code, f"HTTP {resp.status_code}")
            self._count(f"{kind}_failed")
            return None

        path = self._save(file_name, resp.content)
        self.state.mark_done(self.snapshot_id, url, resp.status_code, path, resp.url)
        self._count(f"{kind}_fetched")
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
                    self._count("featured_skipped")
                    continue
                if card.listing_id in self.seen_before:
                    # Already collected in an earlier run: don't download it
                    # again and don't count it toward the cap. (Its current
                    # price is still recorded later, from this results page.)
                    self._count("collected_before_skipped")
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
        """Download every queued ad page, several at a time (the bulk of a run:
        ~7,400 of ~8,000 requests)."""
        todo = self.state.to_fetch(self.snapshot_id, "listing", self.cfg.max_retries)
        log.info("downloading %d listing pages", len(todo))
        done = [0]
        lock = threading.Lock()
        started = time.monotonic()

        def one(row) -> None:
            listing_id = listing_id_from_url(row["url"])
            self.get_page(row["url"], "listing", f"listings/{listing_id}.html.gz", {})
            with lock:
                done[0] += 1
                i = done[0]
            if i % 100 == 0 or i == len(todo):
                rate = i / max(time.monotonic() - started, 1e-9)
                log.info("listings: %d/%d done (%.1f pages/s, %d parallel, %d requests so far)",
                         i, len(todo), rate, int(getattr(getattr(self.client, "limiter", None), "limit", 1)),
                         self.client.requests_made)

        run_parallel(todo, one, self.cfg.max_concurrency, "listing")

    # --- whole run ---------------------------------------------------------
    # --- new-car prices ----------------------------------------------------
    def fetch_pricelists(self, targets: list[ModelTarget]) -> None:
        """One pricelist page per brand (e.g. /new-cars/pricelist/toyota).

        Cheap (~16 requests for 30 models) and stored in the same snapshot as
        the used listings, so new and used prices carry the same date.
        """
        makes = list(dict.fromkeys(t.make for t in targets))   # unique, in config order

        def one(make: str) -> None:
            url = f"{self.cfg.base_url}/new-cars/pricelist/{make}"
            if self.get_page(url, "pricelist", f"pricelist/{make}.html.gz", {"make": make}) is None:
                log.warning("[%s] pricelist page failed; new prices for this brand will be missing", make)

        run_parallel(makes, one, self.cfg.max_concurrency, "pricelist")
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
                # Models are discovered in parallel. Within one model the
                # walk stays sequential: each page gives the next page's URL
                # and the quota count decides when to stop.
                scopes = [(t, c) for t in targets for c in (self.cfg.cities or [None])]
                run_parallel(scopes, lambda tc: self.discover(tc[0], tc[1], cap),
                             self.cfg.max_concurrency, "discovery")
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
