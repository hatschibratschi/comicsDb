"""comicdb web app: a personal comics collection built from comicsbox.it issue pages."""

from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from comicdb import auth as passkeys
from comicdb import export, scraper
from comicdb.db import DB, SORTS
from comicdb.worker import Worker

HERE = Path(__file__).parent
COVER_NAME = re.compile(r"^[A-Za-z0-9_.\-]+\.(?:jpe?g|png|gif|webp)$", re.I)


def create_app(data_dir: str | Path | None = None, start_worker: bool = True) -> FastAPI:
    data = Path(data_dir or os.environ.get("COMICDB_DATA_DIR", "data"))
    covers = data / "covers"
    covers.mkdir(parents=True, exist_ok=True)
    db = DB(data / "comicdb.db")
    worker = Worker(db, covers)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_worker:
            worker.start()
        yield
        worker.stop.set()
        worker.wake.set()

    app = FastAPI(title="comicdb", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db = db
    app.state.worker = worker
    templates = Jinja2Templates(directory=HERE / "templates")
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    # With COMICDB_ORIGIN set, the whole app needs a passkey login (see comicdb/auth.py).
    login = passkeys.from_env(data)
    if login:
        app.include_router(passkeys.router(login))
        app.add_middleware(passkeys.LoginRequired, auth=login)

    def render(request: Request, name: str, **ctx) -> HTMLResponse:
        ctx.setdefault("queue", db.queue())
        ctx["msg"] = request.query_params.get("msg", "")
        ctx["login"] = bool(login)
        return templates.TemplateResponse(request, name, ctx)

    def back(path: str, msg: str = "") -> RedirectResponse:
        return RedirectResponse(path + ("?" + urlencode({"msg": msg}) if msg else ""), status_code=303)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, q: str = "", serie: str = "", sort: str = "series"):
        if sort not in SORTS:
            sort = "series"
        issues = db.issues(q=q, serie=serie, sort=sort)
        return render(
            request, "index.html", issues=issues, q=q, serie=serie, sort=sort,
            series=db.series_counts(), total=db.count(),
        )

    @app.get("/add", response_class=HTMLResponse)
    def add_form(request: Request):
        return render(request, "add.html")

    @app.post("/add")
    def add(urls: str = Form("")):
        added, known, bad = 0, 0, []
        for line in urls.splitlines():
            for word in line.split():
                code = scraper.normalize(word)
                if not code:
                    bad.append(word)
                elif db.has_issue(code):
                    known += 1
                else:
                    db.enqueue(code)
                    added += 1
        worker.wake.set()
        parts = []
        if added:
            parts.append(f"{added} issue(s) queued, they appear below in a moment.")
        if known:
            parts.append(f"{known} already in the collection.")
        if bad:
            parts.append("Not a comicsbox issue: " + ", ".join(bad[:5]) + (" …" if len(bad) > 5 else ""))
        return back("/" if added else "/add", " ".join(parts) or "Nothing to add.")

    @app.get("/issue/{code}", response_class=HTMLResponse)
    def issue_page(request: Request, code: str):
        issue = db.issue(code)
        if not issue:
            raise HTTPException(404, "Not in the collection.")
        return render(request, "issue.html", issue=issue)

    @app.post("/issue/{code}/notes")
    def notes(code: str, notes: str = Form("")):
        db.set_notes(code, notes)
        return back(f"/issue/{code}", "Notes saved.")

    @app.post("/issue/{code}/refresh")
    def refresh(code: str):
        if db.has_issue(code):
            db.enqueue(code)
            worker.wake.set()
        return back(f"/issue/{code}", "Queued for a fresh download from comicsbox.it.")

    @app.post("/issue/{code}/delete")
    def delete(code: str):
        cover = db.delete_issue(code)
        if cover and COVER_NAME.match(cover):
            (covers / cover).unlink(missing_ok=True)
        return back("/", f"{code} deleted.")

    @app.post("/queue/{code}/retry")
    def retry(code: str):
        db.enqueue(code)
        worker.wake.set()
        return back("/")

    @app.post("/queue/{code}/remove")
    def unqueue(code: str):
        db.unqueue(code)
        return back("/")

    @app.get("/covers/{name}")
    def cover(name: str):
        path = covers / name
        if not COVER_NAME.match(name) or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, headers={"Cache-Control": "private, max-age=2592000"})

    @app.get("/export.zip")
    def export_zip():
        body = export.build_zip(db.issues(), covers)
        return Response(
            body,
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="comicdb-obsidian.zip"'},
        )

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("COMICDB_HOST", "127.0.0.1"),
        port=int(os.environ.get("COMICDB_PORT", "7880")),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )
