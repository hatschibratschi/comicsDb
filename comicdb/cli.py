"""comicdb-admin: queue issues from the command line, e.g. a list of links from a Markdown file.

    comicdb-admin add https://www.comicsbox.it/albo/DIABOLIK_566 DMAS_013
    comicdb-admin add < comixList.md
    comicdb-admin list

Queued issues are downloaded by the running app's background worker.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from comicdb import scraper
from comicdb.db import DB


def main() -> None:
    p = argparse.ArgumentParser(prog="comicdb-admin")
    sub = p.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="queue issue links/codes (arguments, or stdin)")
    add.add_argument("items", nargs="*")
    sub.add_parser("list", help="list the collection")
    args = p.parse_args()

    db = DB(Path(os.environ.get("COMICDB_DATA_DIR", "data")) / "comicdb.db")
    if args.cmd == "add":
        words = args.items or sys.stdin.read().split()
        queued = known = 0
        for w in words:
            code = scraper.normalize(w)
            if not code:
                continue
            if db.has_issue(code):
                known += 1
            else:
                db.enqueue(code)
                queued += 1
        print(f"queued {queued}, already there {known}")
    elif args.cmd == "list":
        for i in db.issues():
            titles = " / ".join(s["title"] for s in i["stories"])
            print(f"{i['code']:20} {i['series']} #{i['number']}  {titles}")
