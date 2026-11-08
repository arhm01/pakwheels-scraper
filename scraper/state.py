"""SQLite state table: the fetcher's memory.

Every URL we intend to download gets one row per snapshot:

    (snapshot_id, url) -> status, http_code, fetched_at, file_path, ...

Why this matters:
- **Resumable:** if the run crashes, your laptop sleeps, or you press Ctrl+C,
  the next run with the same --snapshot-id skips everything marked 'done'.
- **No double fetching:** the PRIMARY KEY (snapshot_id, url) makes it
  impossible to queue the same URL twice in one snapshot.
- **Parse stage input:** the parser reads this table to know which raw file
  belongs to which URL and when it was downloaded (needed for "2 days ago").

Why SQLite? It's a single file, ships with Python, needs no server, and
survives crashes (each commit is atomic).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SNAPSHOTS_TABLE = """
CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id  TEXT PRIMARY KEY,
    started_at   TEXT NOT NULL,           -- ISO-8601 UTC
    finished_at  TEXT,
    settings     TEXT                     -- JSON summary of the config used
);
"""

FETCH_STATE_TABLE = """
CREATE TABLE IF NOT EXISTS fetch_state (
    snapshot_id  TEXT NOT NULL,
    url          TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('search', 'listing', 'pricelist')),
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'done', 'failed')),
    http_code    INTEGER,
    fetched_at   TEXT,                    -- ISO-8601 UTC, when the page was downloaded
    file_path    TEXT,                    -- raw file, relative to the data dir
    final_url    TEXT,                    -- after redirects
    attempts     INTEGER NOT NULL DEFAULT 0,
    error        TEXT,
    meta         TEXT,                    -- JSON: model, seller type, page number...
    PRIMARY KEY (snapshot_id, url)
);
"""

FETCH_STATE_INDEX = "CREATE INDEX IF NOT EXISTS ix_state_kind ON fetch_state (snapshot_id, kind, status);"

SCHEMA = SNAPSHOTS_TABLE + FETCH_STATE_TABLE + FETCH_STATE_INDEX


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class StateDB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row      # rows behave like dicts: row["url"]
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Bring databases created by older versions up to date.

        SQLite can't edit a CHECK constraint in place, so allowing the new
        'pricelist' kind means rebuilding the table: rename the old one,
        create the new one, copy every row, drop the old one. It runs in one
        explicit transaction, so a crash halfway leaves the old table as it was.
        """
        sql = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='fetch_state'").fetchone()[0]
        if "'pricelist'" in sql:
            return
        self.conn.execute("BEGIN")
        try:
            self.conn.execute("ALTER TABLE fetch_state RENAME TO fetch_state_old")
            self.conn.execute("DROP INDEX IF EXISTS ix_state_kind")
            self.conn.execute(FETCH_STATE_TABLE)
            self.conn.execute("INSERT INTO fetch_state SELECT * FROM fetch_state_old")
            self.conn.execute("DROP TABLE fetch_state_old")
            self.conn.execute(FETCH_STATE_INDEX)
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("VACUUM")      # give back the space the old copy used

    def close(self) -> None:
        self.conn.close()

    # --- snapshots ---------------------------------------------------------
    def start_snapshot(self, snapshot_id: str, settings: dict) -> bool:
        """Register a snapshot. Returns False if it already existed (= resuming)."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO snapshots (snapshot_id, started_at, settings) VALUES (?, ?, ?)",
            (snapshot_id, utc_now_iso(), json.dumps(settings)),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def snapshot_info(self, snapshot_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM snapshots WHERE snapshot_id = ?", (snapshot_id,)).fetchone()

    def latest_unfinished(self) -> sqlite3.Row | None:
        """The most recent snapshot that was started but never finished."""
        return self.conn.execute(
            "SELECT * FROM snapshots WHERE finished_at IS NULL ORDER BY snapshot_id DESC LIMIT 1").fetchone()

    def listing_ids_downloaded(self, exclude_snapshot: str | None = None) -> set[str]:
        """Every listing id already downloaded in any OTHER snapshot.
        Used by only_new_ads so a weekly run skips ads it already has."""
        rows = self.conn.execute(
            """SELECT DISTINCT json_extract(meta, '$.listing_id') FROM fetch_state
               WHERE kind = 'listing' AND status = 'done' AND snapshot_id != ?""",
            (exclude_snapshot or "",))
        return {r[0] for r in rows if r[0]}

    def finish_snapshot(self, snapshot_id: str) -> None:
        self.conn.execute("UPDATE snapshots SET finished_at = ? WHERE snapshot_id = ?", (utc_now_iso(), snapshot_id))
        self.conn.commit()

    def snapshot_ids(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT snapshot_id FROM snapshots ORDER BY snapshot_id")]

    # --- urls --------------------------------------------------------------
    def add_url(self, snapshot_id: str, url: str, kind: str, meta: dict | None = None) -> bool:
        """Queue a URL. Returns True if it was new, False if already queued."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO fetch_state (snapshot_id, url, kind, meta) VALUES (?, ?, ?, ?)",
            (snapshot_id, url, kind, json.dumps(meta or {})),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def get(self, snapshot_id: str, url: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM fetch_state WHERE snapshot_id = ? AND url = ?", (snapshot_id, url)
        ).fetchone()

    def mark_done(self, snapshot_id: str, url: str, http_code: int, file_path: str, final_url: str) -> None:
        self.conn.execute(
            """UPDATE fetch_state
               SET status='done', http_code=?, fetched_at=?, file_path=?, final_url=?,
                   attempts=attempts+1, error=NULL
               WHERE snapshot_id=? AND url=?""",
            (http_code, utc_now_iso(), file_path, final_url, snapshot_id, url),
        )
        self.conn.commit()

    def mark_failed(self, snapshot_id: str, url: str, http_code: int | None, error: str) -> None:
        self.conn.execute(
            """UPDATE fetch_state
               SET status='failed', http_code=?, fetched_at=?, attempts=attempts+1, error=?
               WHERE snapshot_id=? AND url=?""",
            (http_code, utc_now_iso(), error[:500], snapshot_id, url),
        )
        self.conn.commit()

    def to_fetch(self, snapshot_id: str, kind: str, max_attempts: int = 3) -> list[sqlite3.Row]:
        """Rows still needing a download: pending, or failed but not given up on."""
        return self.conn.execute(
            """SELECT * FROM fetch_state
               WHERE snapshot_id=? AND kind=? AND status != 'done' AND attempts < ?
               ORDER BY rowid""",
            (snapshot_id, kind, max_attempts),
        ).fetchall()

    def rows(self, snapshot_id: str | None = None, kind: str | None = None, status: str | None = "done"):
        sql, args = "SELECT * FROM fetch_state WHERE 1=1", []
        for col, val in (("snapshot_id", snapshot_id), ("kind", kind), ("status", status)):
            if val is not None:
                sql += f" AND {col} = ?"
                args.append(val)
        return self.conn.execute(sql + " ORDER BY rowid", args).fetchall()

    def count_listings(self, snapshot_id: str, scope: str, seller_type: str) -> int:
        """How many listings are already queued for one (model[, city], seller) scope.
        Used when resuming, so the per-model cap isn't exceeded."""
        return self.conn.execute(
            """SELECT COUNT(*) FROM fetch_state
               WHERE snapshot_id=? AND kind='listing'
                 AND json_extract(meta, '$.scope') = ?
                 AND json_extract(meta, '$.seller_type') = ?""",
            (snapshot_id, scope, seller_type),
        ).fetchone()[0]

    def prune_pending(self, snapshot_id: str, keep_scopes: set[str], dry_run: bool = False) -> dict[str, int]:
        """Remove listing rows that were queued but NOT yet downloaded and whose
        scope (model[/city]) is no longer in the config. Used after editing the
        model list mid-snapshot. Downloaded ('done') rows are never touched.
        Returns {scope: rows removed (or that would be removed)}."""
        rows = self.conn.execute(
            """SELECT rowid, json_extract(meta, '$.scope') AS scope FROM fetch_state
               WHERE snapshot_id=? AND kind='listing' AND status != 'done'""",
            (snapshot_id,),
        ).fetchall()
        doomed = [r for r in rows if r["scope"] not in keep_scopes]
        counts: dict[str, int] = {}
        for r in doomed:
            counts[r["scope"]] = counts.get(r["scope"], 0) + 1
        if not dry_run and doomed:
            self.conn.executemany("DELETE FROM fetch_state WHERE rowid = ?", [(r["rowid"],) for r in doomed])
            self.conn.commit()
        return counts

    def summary(self, snapshot_id: str) -> dict[str, int]:
        """{'search/done': 12, 'listing/pending': 40, ...}"""
        out = {}
        for r in self.conn.execute(
            "SELECT kind, status, COUNT(*) FROM fetch_state WHERE snapshot_id=? GROUP BY kind, status",
            (snapshot_id,),
        ):
            out[f"{r[0]}/{r[1]}"] = r[2]
        return out
