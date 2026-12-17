"""Issues entered by hand, for books that comicsbox.it doesn't list (yet).

An issue is described in a small JSON file (see manual/ in the repo and the readme) and imported with
`comicdb-admin import FILE`. It is stored like a downloaded issue, under a code that starts with
MANUAL_, so the worker and "download again" leave it alone. Importing the same code again replaces
the issue and keeps your notes.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import httpx

from comicdb import scraper
from comicdb.db import DB
from comicdb.scraper import CODE_RE, Issue, ScrapeError, Story

PREFIX = "MANUAL_"
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}
ISSUE_KEYS = {
    "code", "series", "number", "subtitle", "publisher", "date", "date_raw", "url",
    "cover_url", "cover_artist", "description", "stories",
}
STORY_KEYS = {"serie", "title", "credits", "synopsis", "pages"}


def is_manual(code: str) -> bool:
    return code.upper().startswith(PREFIX)


def manual_code(code: str) -> str:
    """'gdkmag_2026' → 'MANUAL_GDKMAG_2026' (the prefix is added when missing)."""
    code = code.strip().upper()
    if not is_manual(code):
        code = PREFIX + code
    if not CODE_RE.match(code):
        raise ValueError(f"Bad code {code!r}: use letters, digits, _ . - only.")
    return code


def parse(data: dict) -> Issue:
    """Check one issue description (a dict from the JSON file) and turn it into an Issue."""
    if not isinstance(data, dict):
        raise ValueError("Each issue must be a JSON object.")
    unknown = set(data) - ISSUE_KEYS
    if unknown:
        raise ValueError(f"Unknown field(s): {', '.join(sorted(unknown))}")
    for key in ("code", "series"):
        if not str(data.get(key, "")).strip():
            raise ValueError(f"Missing {key!r}.")

    stories = []
    for n, s in enumerate(data.get("stories") or [], 1):
        unknown = set(s) - STORY_KEYS
        if unknown:
            raise ValueError(f"Story {n}: unknown field(s): {', '.join(sorted(unknown))}")
        if not str(s.get("title", "")).strip():
            raise ValueError(f"Story {n}: missing 'title'.")
        credits = []
        for c in s.get("credits") or []:
            if not str(c.get("name", "")).strip():
                raise ValueError(f"Story {n}: a credit without 'name'.")
            credits.append({"name": c["name"].strip(), "role": str(c.get("role", "")).strip()})
        stories.append(Story(
            serie=str(s.get("serie") or data["series"]).strip(),
            title=s["title"].strip(),
            credits=credits,
            synopsis=str(s.get("synopsis", "")).strip(),
            pages=int(s["pages"]) if s.get("pages") else None,
        ))

    date_raw = str(data.get("date_raw", "")).strip()
    return Issue(
        code=manual_code(str(data["code"])),
        url=str(data.get("url", "")).strip(),
        series=str(data["series"]).strip(),
        number=str(data.get("number", "")).strip(),
        subtitle=str(data.get("subtitle", "")).strip(),
        publisher=str(data.get("publisher", "")).strip(),
        date_raw=date_raw,
        date=str(data.get("date", "")).strip() or scraper.parse_date(date_raw),
        cover_src=str(data.get("cover_url", "")).strip() or None,
        cover_artist=str(data.get("cover_artist", "")).strip(),
        description=str(data.get("description", "")).strip(),
        stories=stories,
    )


def fetch_cover(url: str, http: httpx.Client) -> tuple[bytes, str]:
    """Download a cover image from any http(s) URL → (bytes, file extension)."""
    if urlparse(url).scheme not in ("http", "https"):
        raise ScrapeError(f"cover_url must be an http(s) link, not {url!r}.")
    try:
        r = http.get(url)
    except httpx.HTTPError as e:
        raise ScrapeError(f"Cover not reachable: {e}") from None
    ext = IMAGE_TYPES.get(r.headers.get("content-type", "").split(";")[0].strip())
    if r.status_code != 200 or not ext:
        raise ScrapeError(f"Cover download failed (HTTP {r.status_code}, {r.headers.get('content-type')}).")
    return r.content, ext


def import_issue(db: DB, covers: Path, data: dict, http: httpx.Client) -> Issue:
    """Store one hand-made issue, with its cover downloaded into covers/ (replaced on re-import)."""
    issue = parse(data)
    cover_file = None
    if issue.cover_src:
        content, ext = fetch_cover(issue.cover_src, http)
        covers.mkdir(parents=True, exist_ok=True)
        for old in covers.glob(f"{issue.code}.*"):
            old.unlink()
        cover_file = issue.code + ext
        tmp = covers / (cover_file + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(covers / cover_file)
    elif (old := db.issue(issue.code)) and old["cover_file"]:
        cover_file = old["cover_file"]  # keep the cover when the JSON no longer names one
    db.save_issue(issue, cover_file)
    return issue
