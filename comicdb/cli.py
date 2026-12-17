"""comicdb-admin: queue issues from the command line, e.g. a list of links from a Markdown file.

    comicdb-admin add https://www.comicsbox.it/albo/DIABOLIK_566 DMAS_013
    comicdb-admin add < comixList.md
    comicdb-admin list
    comicdb-admin import manual/GDKMAG_2026.json      # an issue entered by hand (see comicdb/manual.py)
    comicdb-admin import < manual/GDKMAG_2026.json    # same, from stdin (e.g. into the container)

Queued issues are downloaded by the running app's background worker.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from comicdb import manual, scraper
from comicdb.db import DB


def main() -> None:
    p = argparse.ArgumentParser(prog="comicdb-admin")
    sub = p.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="queue issue links/codes (arguments, or stdin)")
    add.add_argument("items", nargs="*")
    sub.add_parser("list", help="list the collection")
    imp = sub.add_parser("import", help="add or replace issues described in JSON files (or stdin)")
    imp.add_argument("files", nargs="*", type=Path)
    args = p.parse_args()

    data_dir = Path(os.environ.get("COMICDB_DATA_DIR", "data"))
    db = DB(data_dir / "comicdb.db")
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
    elif args.cmd == "import":
        texts = [f.read_text() for f in args.files] if args.files else [sys.stdin.read()]
        items = []
        for text in texts:
            data = json.loads(text)
            items += data if isinstance(data, list) else [data]
        failed = 0
        with scraper.client() as http:
            for data in items:
                try:
                    issue = manual.import_issue(db, data_dir / "covers", data, http)
                except (ValueError, scraper.ScrapeError) as e:
                    failed += 1
                    print(f"!! {data.get('code', '?') if isinstance(data, dict) else '?'}: {e}", file=sys.stderr)
                    continue
                print(f"imported {issue.code}: {issue.series} #{issue.number}, {len(issue.stories)} stories")
        sys.exit(1 if failed else 0)
    elif args.cmd == "list":
        for i in db.issues():
            titles = " / ".join(s["title"] for s in i["stories"])
            print(f"{i['code']:20} {i['series']} #{i['number']}  {titles}")
