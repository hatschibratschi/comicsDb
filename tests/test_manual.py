import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from comicdb import manual, scraper
from comicdb.app import create_app

BOOK = json.loads((Path(__file__).parent.parent / "manual" / "GDKMAG_2026.json").read_text())


def http(status=200, ctype="image/jpeg", body=b"jpg"):
    return httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(status, headers={"content-type": ctype}, content=body)
    ))


def test_parse_book():
    issue = manual.parse(BOOK)
    assert issue.code == "MANUAL_GDKMAG_2026"
    assert issue.series == "Il grande Diabolik Magnum" and issue.date == "2026-05-01"
    assert [s.title for s in issue.stories] == ["Il nemico ritrovato", "Per la testa di Diabolik", "Diabolik contro Eva"]
    assert issue.is_collection and issue.stories[0].credits[0] == {"name": "Mario Gomboli", "role": "script"}


def test_parse_defaults_and_errors():
    issue = manual.parse({"code": "x_1", "series": "S", "date_raw": "Giugno 2025", "stories": [{"title": "T"}]})
    assert issue.code == "MANUAL_X_1" and issue.date == "2025-06-01" and issue.stories[0].serie == "S"
    for bad in ({"series": "S"}, {"code": "a b", "series": "S"}, {"code": "X", "series": "S", "titel": "typo"},
                {"code": "X", "series": "S", "stories": [{"credits": []}]}):
        with pytest.raises(ValueError):
            manual.parse(bad)


def test_import_and_page(tmp_path, monkeypatch):
    monkeypatch.setenv("COMICDB_ORIGIN", "")
    app = create_app(tmp_path, start_worker=False)
    db, covers = app.state.db, tmp_path / "covers"
    manual.import_issue(db, covers, BOOK, http())
    assert (covers / "MANUAL_GDKMAG_2026.jpg").read_bytes() == b"jpg"
    db.set_notes("MANUAL_GDKMAG_2026", "on the shelf")
    manual.import_issue(db, covers, {**BOOK, "cover_url": ""}, http())  # re-import: notes and cover stay
    issue = db.issue("MANUAL_GDKMAG_2026")
    assert issue["notes"] == "on the shelf" and issue["cover_file"] == "MANUAL_GDKMAG_2026.jpg"
    assert len(issue["stories"]) == 3

    c = TestClient(app)
    page = c.get("/issue/MANUAL_GDKMAG_2026").text
    assert "entered by hand" in page and "Download again" not in page and "Diabolik contro Eva" in page
    assert "Entered by hand" in c.post("/issue/MANUAL_GDKMAG_2026/refresh").text
    assert db.queue() == []
    assert "Il grande Diabolik Magnum" in c.get("/?q=Cerveglieri").text
    assert scraper.normalize("MANUAL_GDKMAG_2026") is None  # never sent to comicsbox.it


def test_bad_cover(tmp_path):
    from comicdb.db import DB
    db = DB(tmp_path / "c.db")
    with pytest.raises(scraper.ScrapeError):
        manual.import_issue(db, tmp_path, BOOK, http(ctype="text/html"))
    with pytest.raises(scraper.ScrapeError):
        manual.import_issue(db, tmp_path, {**BOOK, "cover_url": "file:///etc/passwd"}, http())
    assert db.issue("MANUAL_GDKMAG_2026") is None
