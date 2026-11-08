"""`python -m scraper schedule install|remove|status|test`: weekly runs on macOS.

Uses launchd, macOS's built-in scheduler (the Mac equivalent of cron). A
small "agent" file in ~/Library/LaunchAgents tells launchd to start
`python -m scraper run` at a fixed weekday and time. Why launchd and not cron:
if the Mac is ASLEEP at that time, launchd runs the job as soon as it wakes
(cron would just skip it). If the Mac is switched OFF, the run is skipped
until the next week.

The job runs under `caffeinate -i`, which stops the Mac from going to sleep
until the run ends (the lid must stay open, or the Mac must be plugged in
with an external display).
"""

from __future__ import annotations

import json
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

from scraper.config import PROJECT_ROOT, Config

LABEL = "local.pakwheels-scraper.weekly"
DAYS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}


def _plist_path(label: str = LABEL) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def _domain() -> str:
    return f"gui/{os.getuid()}"


def build_plist(cfg: Config, day: str, hour: int, minute: int, label: str = LABEL,
                extra_args: tuple[str, ...] = (), run_at_load: bool = False) -> dict:
    return {
        "Label": label,
        # sys.executable = the project's .venv python when started via .venv/bin/python
        "ProgramArguments": ["/usr/bin/caffeinate", "-i", sys.executable, "-m", "scraper", "run", *extra_args],
        "WorkingDirectory": str(PROJECT_ROOT),
        "StartCalendarInterval": {"Weekday": DAYS[day], "Hour": hour, "Minute": minute},
        "RunAtLoad": run_at_load,
        "StandardOutPath": str(cfg.log_dir / "launchd.out.log"),
        "StandardErrorPath": str(cfg.log_dir / "launchd.err.log"),
    }


def _load(plist: dict, label: str) -> None:
    path = _plist_path(label)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump(plist, f)
    _launchctl("bootout", f"{_domain()}/{label}")        # replace an older version, if any
    r = _launchctl("bootstrap", _domain(), str(path))
    if r.returncode != 0:
        raise RuntimeError(f"launchctl bootstrap failed: {r.stderr.strip() or r.stdout.strip()}")


def _unload(label: str) -> bool:
    _launchctl("bootout", f"{_domain()}/{label}")
    path = _plist_path(label)
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


def install(cfg: Config, day: str = "sun", at: str = "22:00") -> str:
    hour, minute = (int(x) for x in at.split(":"))
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    _load(build_plist(cfg, day, hour, minute), LABEL)
    return f"installed: every {day.title()} at {hour:02d}:{minute:02d} ({_plist_path()})"


def remove() -> str:
    return "removed" if _unload(LABEL) else "no schedule was installed"


def status(cfg: Config) -> str:
    lines = []
    path = _plist_path()
    if path.exists():
        with open(path, "rb") as f:
            when = plistlib.load(f)["StartCalendarInterval"]
        day = next(k for k, v in DAYS.items() if v == when["Weekday"])
        lines.append(f"schedule: every {day.title()} at {when['Hour']:02d}:{when['Minute']:02d}")
        loaded = _launchctl("print", f"{_domain()}/{LABEL}").returncode == 0
        lines.append(f"launchd: {'loaded' if loaded else 'NOT loaded (run `schedule install` again)'}")
    else:
        lines.append("schedule: not installed")
    last = cfg.log_dir / "last_run.json"
    lines.append("last run: " + (last.read_text().strip() if last.exists() else "never"))
    return "\n".join(lines)


def test(cfg: Config, timeout_s: int = 60) -> str:
    """Prove launchd can actually start the job: run `run --dry-run` through
    launchd once (a temporary agent), wait for its status file, clean up.
    Catches the classic problem of macOS blocking background jobs from
    reading ~/Documents."""
    label = LABEL + ".test"
    last = cfg.log_dir / "last_run.json"
    before = last.stat().st_mtime if last.exists() else 0
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    _load(build_plist(cfg, "sun", 0, 0, label=label, extra_args=("--dry-run",), run_at_load=True), label)
    try:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if last.exists() and last.stat().st_mtime > before:
                result = json.loads(last.read_text())
                if result.get("status") == "dry_run":
                    return f"OK: launchd started the scraper (it would use snapshot {result['snapshot_id']})"
            time.sleep(1)
        err = cfg.log_dir / "launchd.err.log"
        tail = err.read_text()[-600:] if err.exists() else ""
        return ("FAILED: launchd did not complete a dry run within "
                f"{timeout_s}s. Last errors:\n{tail}\nIf you see 'Operation not permitted', give "
                "Python 'Full Disk Access' (System Settings > Privacy & Security), or move the "
                "project out of ~/Documents.")
    finally:
        _unload(label)
