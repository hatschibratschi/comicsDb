"""Read an issue ("albo") page from comicsbox.it: header, cover and the stories in it.

An issue is one page, e.g. https://www.comicsbox.it/albo/DMAS_013. It holds one story, or several
when it is a collection (then the page subtitle is the collection's name).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

BASE = "https://www.comicsbox.it"
USER_AGENT = "comicdb/0.1 (personal collection)"
TIMEOUT = 30

CODE_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
URL_RE = re.compile(r"^(?:https?://)?(?:www\.)?comicsbox\.it/albo/([A-Za-z0-9_.\-]+)/?(?:[?#].*)?$", re.I)
COVER_RE = re.compile(r"^/cover/([A-Za-z0-9_.\-]+\.(?:jpe?g|png|gif|webp))$", re.I)

MONTHS = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}


class ScrapeError(Exception):
    pass


@dataclass
class Story:
    serie: str
    title: str
    credits: list[dict] = field(default_factory=list)  # [{"name": ..., "role": ...}]
    synopsis: str = ""
    pages: int | None = None


@dataclass
class Issue:
    code: str
    url: str
    series: str
    number: str
    subtitle: str = ""
    publisher: str = ""
    date_raw: str = ""
    date: str | None = None  # ISO, first of the month
    cover_src: str | None = None  # e.g. /cover/DMAS_013.jpg
    cover_artist: str = ""
    description: str = ""
    stories: list[Story] = field(default_factory=list)

    @property
    def is_collection(self) -> bool:
        return len(self.stories) > 1


def normalize(text: str) -> str | None:
    """A comicsbox issue URL or bare code (DIABOLIK_566) → its issue code, else None."""
    text = text.strip().lstrip("-*• ").strip()
    if not text:
        return None
    m = URL_RE.match(text)
    if m:
        return m.group(1).upper()
    if CODE_RE.match(text) and "_" in text:
        return text.upper()
    return None


def issue_url(code: str) -> str:
    return f"{BASE}/albo/{code}"


def parse_date(text: str) -> str | None:
    """'Giugno 2025' → '2025-06-01'; also takes 3-letter months ('Giu 2025') and a bare year."""
    words = text.lower().split()
    year = next((int(w) for w in words if w.isdigit() and len(w) == 4), None)
    if not year:
        return None
    month = 1
    for w in words:
        for name, number in MONTHS.items():
            if w == name or (len(w) >= 3 and name.startswith(w)):
                month = number
                break
    return date(year, month, 1).isoformat()


def _text(node: Tag | None) -> str:
    return " ".join(node.get_text(" ", strip=True).split()) if node else ""


def _credits(details: Tag) -> list[dict]:
    credits: list[dict] = []
    for a in details.find_all("a", href=re.compile(r"^/autore/")):
        role = ""
        after = a.next_sibling
        if isinstance(after, NavigableString):
            m = re.search(r"\(([^)]+)\)", after)
            if m:
                role = m.group(1).strip()
        credit = {"name": _text(a), "role": role}
        if credit not in credits:  # the site sometimes lists a person twice for the same job
            credits.append(credit)
    return credits


def _story(block: Tag, fallback_serie: str) -> Story | None:
    details = block.find(class_="alboita_dettagli")
    if not details:
        return None
    first = next((c for c in details.contents if isinstance(c, NavigableString) and c.strip()), None)
    serie = " ".join(first.split()) if first else fallback_serie
    title = _text(details.find(class_="titolo_storia"))
    pages_text = _text(block.find(class_="pages"))
    pages = int(m.group(1)) if (m := re.search(r"(\d+)", pages_text)) else None
    return Story(
        serie=serie,
        title=title,
        credits=_credits(details),
        synopsis=_text(block.find(class_="sinossi")),
        pages=pages,
    )


def parse(html: str, code: str) -> Issue:
    soup = BeautifulSoup(html, "html.parser")
    head = soup.find(id="intestazione")
    h1 = head.find("h1") if head else None
    if not h1:
        raise ScrapeError("This page has no issue on it (wrong code?).")

    sub = h1.find(id="subtitolo_issue")
    subtitle = _text(sub).lstrip("|").strip() if sub else ""
    if sub:
        sub.extract()
    heading = _text(h1)
    series, _, number = heading.rpartition("#")
    if not series:
        series, number = heading, ""

    date_raw = _text(soup.find(id="data_issue"))
    cover = soup.select_one("#container_cover_cb img")
    cover_src = cover.get("src") if cover else None
    if cover_src and not COVER_RE.match(cover_src):
        cover_src = None
    artist = soup.select_one("#cover_autore .colorblu")

    issue = Issue(
        code=code,
        url=issue_url(code),
        series=series.strip(),
        number=number.strip(),
        subtitle=subtitle,
        publisher=_text(soup.find(id="editore_issue")),
        date_raw=date_raw,
        date=parse_date(date_raw),
        cover_src=cover_src,
        cover_artist=_text(artist),
        description=_text(soup.find(id="descrizione_ita")),
    )
    main = soup.find(id="maintext_albo")
    if main:
        for block in main.find_all("div", class_="alboita_right"):
            story = _story(block, issue.series)
            if story:
                issue.stories.append(story)
    return issue


def client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, follow_redirects=True
    )


def fetch(code: str, http: httpx.Client) -> Issue:
    try:
        r = http.get(issue_url(code))
    except httpx.HTTPError as e:
        raise ScrapeError(f"comicsbox.it not reachable: {e}") from None
    if r.status_code == 404:
        raise ScrapeError("comicsbox.it doesn't know this issue (404).")
    if r.status_code != 200:
        raise ScrapeError(f"comicsbox.it answered HTTP {r.status_code}.")
    return parse(r.text, code)


def fetch_cover(src: str, http: httpx.Client) -> bytes:
    if not COVER_RE.match(src):
        raise ScrapeError(f"Unexpected cover path {src!r}.")
    try:
        r = http.get(BASE + src)
    except httpx.HTTPError as e:
        raise ScrapeError(f"Cover not reachable: {e}") from None
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        raise ScrapeError(f"Cover download failed (HTTP {r.status_code}).")
    return r.content
