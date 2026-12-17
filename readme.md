# comicdb

A personal comics collection as a small web app. Paste [comicsbox.it](https://www.comicsbox.it) issue
links (e.g. `https://www.comicsbox.it/albo/DIABOLIK_566`, or just `DIABOLIK_566`). The app downloads each
issue page in the background, then stores the series, number, publisher, date, cover and every story in
the issue (title, credits, synopsis) in SQLite.

- Browse the covers, search (title, author, series, notes), filter by series, sort by number, date or when added.
- Collections (e.g. *Diabolik Magnum*) list each story with its own credits.
- Your own notes per issue, "download again", delete.
- **⇩ Obsidian** downloads everything as a zip in the old vault layout (`Bibliothek/<serie>/<title>_<vol>.md`
  with only YAML front matter + `Bibliothek/images/cover/…`), for Obsidian Bases.

Live at https://comicdb.178-104-161-250.sslip.io (passkey login). This replaces the earlier R script
(`_source.R` / `overview.qmd`, see git history), which wrote the Markdown files straight into the vault.

## Run locally

```sh
uv sync
uv run comicdb            # http://127.0.0.1:7880, no login while COMICDB_ORIGIN is unset
uv run pytest
```

Data lives in `data/` (`COMICDB_DATA_DIR`): `comicdb.db`, `covers/`, `auth/`.
Queue many links from the shell: `uv run comicdb-admin add < comixList.md` (or `docker compose exec -T comicdb comicdb-admin add < comixList.md`).

## Server (hub)

Same pattern as parla/fitness: clone to `~/git/github/comicsDb`, `.env` with

```
COMPOSE_FILE=compose.yaml:compose.server.yaml
COMICDB_ORIGIN=https://comicdb.178-104-161-250.sslip.io
NEXTCLOUD_SHARE_URL=...
```

then `docker compose up -d --build`, and a Caddy block `reverse_proxy comicdb:7880`.
First passkey: `docker compose logs comicdb | grep setup=` and open the link. More passkeys under 🔑.
Deploy updates: `git pull --ff-only && docker compose up -d --build`.
Backup: `scripts/backup.sh` (cron 03:55) uploads the database + covers to the Nextcloud share, keeps 10.
