"""One place to configure logging: same messages to the console and to a file.

The console is for watching a run live; logs/scraper.log is for reading
afterwards ("why did page 7 fail at 2am?"). The file is appended to, so you
keep a history across runs.
"""

import logging
from pathlib import Path


def setup_logging(log_dir: Path, level: int = logging.INFO) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()  # avoid duplicate lines if setup is called twice

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)

    file = logging.FileHandler(log_dir / "scraper.log", encoding="utf-8")
    file.setFormatter(fmt)
    root.addHandler(file)

    # requests/urllib3 are chatty at INFO; we only want their warnings.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return logging.getLogger("scraper")
