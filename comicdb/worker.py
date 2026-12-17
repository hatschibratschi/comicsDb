"""Background thread that works through the queue: fetch each issue page and its cover, one at a time."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from comicdb import scraper
from comicdb.db import DB

# comicsbox.it is a small site: one request at a time, with generous pauses.
PAUSE = float(os.environ.get("COMICDB_PAUSE", "5"))  # seconds after each issue
COVER_PAUSE = 2.0  # seconds between an issue page and its cover
ERROR_PAUSE = 60.0  # back off after a failure (timeout, 5xx, …)


class Worker:
    def __init__(self, db: DB, covers: Path):
        self.db = db
        self.covers = covers
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="comicdb-worker", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def run(self) -> None:
        with scraper.client() as http:
            while not self.stop.is_set():
                code = self.db.next_pending()
                if not code:
                    self.wake.wait(timeout=60)
                    self.wake.clear()
                    continue
                pause = PAUSE
                try:
                    fetch_issue(self.db, self.covers, code, http)
                    print(f"fetched {code}", flush=True)
                except Exception as e:  # noqa: BLE001 - every failure goes to the queue entry
                    self.db.queue_error(code, str(e) or type(e).__name__)
                    print(f"!! {code}: {e}", flush=True)
                    pause = ERROR_PAUSE
                self.stop.wait(pause)


def fetch_issue(db: DB, covers: Path, code: str, http) -> None:
    issue = scraper.fetch(code, http)
    cover_file = None
    if issue.cover_src:
        name = Path(issue.cover_src).name
        path = covers / name
        if not path.exists():
            time.sleep(COVER_PAUSE)
            data = scraper.fetch_cover(issue.cover_src, http)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        cover_file = name
    db.save_issue(issue, cover_file)
