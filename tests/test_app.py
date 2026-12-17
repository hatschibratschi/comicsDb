import io
import zipfile
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from comicdb import scraper
from comicdb.app import create_app

FIX = Path(__file__).parent / "fixtures"


def make(tmp_path, monkeypatch, origin=""):
    monkeypatch.setenv("COMICDB_ORIGIN", origin)
    app = create_app(tmp_path, start_worker=False)
    db = app.state.db
    for code in ("DIABOLIK_566", "DMAS_013"):
        (tmp_path / "covers" / f"{code}.jpg").write_bytes(b"jpg")
        db.save_issue(scraper.parse((FIX / f"{code}.html").read_text(), code), f"{code}.jpg")
    return app, db


def test_pages(tmp_path, monkeypatch):
    app, db = make(tmp_path, monkeypatch)
    c = TestClient(app)
    r = c.get("/")
    assert r.status_code == 200 and "Diabolik Magnum" in r.text and "Realtà simulata" in r.text
    assert "Lo strangolatore" not in c.get("/?q=Zaniboni").text
    assert "Diabolik Magnum" in c.get("/?q=Cubbino strangolatore").text
    assert c.get("/issue/DMAS_013").status_code == 200
    assert c.get("/issue/NOPE_1").status_code == 404
    assert c.get("/covers/DMAS_013.jpg").content == b"jpg"
    assert c.get("/covers/..%2Fcomicdb.db").status_code == 404
    for sort in ("date", "added", "bogus"):
        assert c.get(f"/?sort={sort}").status_code == 200


def test_add_and_queue(tmp_path, monkeypatch):
    app, db = make(tmp_path, monkeypatch)
    c = TestClient(app)
    r = c.post("/add", data={"urls": "- https://www.comicsbox.it/albo/TEX_100\nDMAS_013 junk"})
    assert "1 issue(s) queued" in r.text and "already in the collection" in r.text and "junk" in r.text
    assert [q["code"] for q in db.queue()] == ["TEX_100"]
    db.queue_error("TEX_100", "boom")
    c.post("/queue/TEX_100/retry")
    assert db.queue()[0]["status"] == "pending"
    c.post("/queue/TEX_100/remove")
    assert db.queue() == []


def test_notes_delete(tmp_path, monkeypatch):
    app, db = make(tmp_path, monkeypatch)
    c = TestClient(app)
    c.post("/issue/DMAS_013/notes", data={"notes": "on the shelf"})
    assert db.issue("DMAS_013")["notes"] == "on the shelf"
    c.post("/issue/DMAS_013/refresh")
    assert db.issue("DMAS_013")["notes"] == "on the shelf"  # survives re-saving
    c.post("/issue/DIABOLIK_566/delete")
    assert db.issue("DIABOLIK_566") is None
    assert not (tmp_path / "covers" / "DIABOLIK_566.jpg").exists()


def test_export(tmp_path, monkeypatch):
    app, db = make(tmp_path, monkeypatch)
    z = zipfile.ZipFile(io.BytesIO(TestClient(app).get("/export.zip").content))
    names = z.namelist()
    assert "Bibliothek/Diabolik/Lo strangolatore_13.md" in names
    assert "Bibliothek/images/cover/DMAS_013.jpg" in names
    text = z.read("Bibliothek/Diabolik/Lo strangolatore_13.md").decode()
    props = yaml.safe_load(text.split("---")[1])
    assert props["serie"] == "Diabolik" and props["series"] == "Diabolik Magnum"
    assert props["collection"] == "Serial killer" and props["vol"] == "13"
    assert str(props["date"]) == "2025-06-01" and props["editor"] == "Astorina"
    assert props["image"] == "Bibliothek/images/cover/DMAS_013.jpg"
    assert props["script"] and props["art"]
    single = yaml.safe_load(z.read("Bibliothek/Diabolik/Realtà simulata_566.md").decode().split("---")[1])
    assert single["collection"] == ""


def test_login_required(tmp_path, monkeypatch, capsys):
    app, db = make(tmp_path, monkeypatch, origin="https://comicdb.example.org")
    c = TestClient(app, base_url="https://comicdb.example.org")
    assert "login#setup=" in capsys.readouterr().out
    r = c.get("/", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert c.get("/covers/DMAS_013.jpg").status_code == 401
    assert c.post("/add", data={"urls": "TEX_1"}).status_code == 401
    assert c.get("/healthz").status_code == 200
    assert c.get("/login").status_code == 200
    assert c.get("/auth/status").json() == {"loggedIn": False, "passkeys": False}
    # a valid session cookie opens the app
    from comicdb import auth
    a = auth.Auth(tmp_path, "https://comicdb.example.org")
    c.cookies.set(auth.COOKIE, a.session_value())
    assert c.get("/").status_code == 200
