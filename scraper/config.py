"""Load and validate config.yaml.

Why a dataclass instead of passing the raw dict around?
- Typos fail loudly at startup (``cfg.max_listngs`` -> AttributeError) instead of
  silently returning None deep inside a 4-hour run.
- Your editor can autocomplete fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

# The project root is the folder that contains this package (scraper/..).
PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class ModelTarget:
    make: str      # URL slug, e.g. "toyota"
    model: str     # URL slug, e.g. "corolla"
    label: str     # human name, e.g. "Toyota Corolla"


@dataclass(frozen=True)
class Config:
    source: str
    base_url: str
    models: list[ModelTarget]
    cities: list[str]
    max_listings_per_model: int
    max_pages_per_search: int
    seller_split: str
    start_concurrency: int
    max_concurrency: int
    ramp_up_after: int
    min_interval_seconds: float
    timeout_seconds: float
    max_retries: int
    user_agent: str
    max_consecutive_blocks: int
    skip_featured: bool = True
    max_empty_pages: int = 3
    backfill_shortfall: bool = True
    only_new_ads: bool = True
    resume_within_hours: float = 48
    keep_raw_snapshots: int = 1
    quality: dict = field(default_factory=dict)
    data_dir: Path = PROJECT_ROOT / "data"
    log_dir: Path = PROJECT_ROOT / "logs"
    report_dir: Path = PROJECT_ROOT / "reports"

    # Convenience paths derived from data_dir, so every module agrees on them.
    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw" / self.source

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def state_db(self) -> Path:
        return self.data_dir / "state.sqlite"


def _resolve(p: str) -> Path:
    """Relative paths in the config are relative to the project root, not to
    wherever you happen to run the command from."""
    path = Path(p)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_config(path: str | Path = PROJECT_ROOT / "config.yaml") -> Config:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)  # safe_load never executes code embedded in YAML

    models = [ModelTarget(**m) for m in raw["models"]]
    if "delay_seconds" in raw:
        raise ValueError("config.yaml: `delay_seconds` was replaced by http.start_concurrency / "
                         "max_concurrency / min_interval_seconds (see config.yaml comments)")
    http = raw["http"]
    paths = raw.get("paths", {})

    cfg = Config(
        source=raw.get("source", "pakwheels"),
        base_url=raw["base_url"].rstrip("/"),
        models=models,
        cities=[c.strip().lower() for c in (raw.get("cities") or [])],
        max_listings_per_model=int(raw.get("max_listings_per_model", 300)),
        max_pages_per_search=int(raw.get("max_pages_per_search", 20)),
        seller_split=raw.get("seller_split", "proportional"),
        start_concurrency=int(http.get("start_concurrency", 4)),
        max_concurrency=int(http.get("max_concurrency", 8)),
        ramp_up_after=int(http.get("ramp_up_after", 10)),
        min_interval_seconds=float(http.get("min_interval_seconds", 0.15)),
        timeout_seconds=float(http.get("timeout_seconds", 30)),
        max_retries=int(http.get("max_retries", 3)),
        user_agent=http["user_agent"],
        max_consecutive_blocks=int(http.get("max_consecutive_blocks", 3)),
        skip_featured=bool(raw.get("skip_featured", True)),
        max_empty_pages=int(raw.get("max_empty_pages", 3)),
        backfill_shortfall=bool(raw.get("backfill_shortfall", True)),
        only_new_ads=bool(raw.get("only_new_ads", True)),
        resume_within_hours=float(raw.get("resume_within_hours", 48)),
        keep_raw_snapshots=int(raw.get("keep_raw_snapshots", 1)),
        quality=raw.get("quality", {}),
        data_dir=_resolve(paths.get("data_dir", "data")),
        log_dir=_resolve(paths.get("log_dir", "logs")),
        report_dir=_resolve(paths.get("report_dir", "reports")),
    )
    _validate(cfg)
    return cfg


def _validate(cfg: Config) -> None:
    if not cfg.models:
        raise ValueError("config.yaml: `models` must list at least one model")
    if not 1 <= cfg.start_concurrency <= cfg.max_concurrency:
        raise ValueError("config.yaml: http.start_concurrency must be between 1 and max_concurrency")
    if cfg.max_concurrency > 16:
        # A hard ceiling so a typo can't turn the scraper into a flood.
        raise ValueError("config.yaml: http.max_concurrency above 16 is not allowed")
    if cfg.min_interval_seconds < 0.05:
        raise ValueError("config.yaml: http.min_interval_seconds must be at least 0.05")
    if cfg.seller_split not in {"proportional", "private_only", "equal"}:
        raise ValueError("config.yaml: seller_split must be proportional | private_only | equal")
    if cfg.keep_raw_snapshots < 0:
        raise ValueError("config.yaml: keep_raw_snapshots must be 0 or more")
    if "python-requests" in cfg.user_agent.lower():
        raise ValueError("config.yaml: PakWheels blocks 'python-requests' user agents; use a custom one")
