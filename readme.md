# comicdb

A personal comics collection as a small web app. Paste [comicsbox.it](https://www.comicsbox.it) issue
links (e.g. `https://www.comicsbox.it/albo/DIABOLIK_566`, or just `DIABOLIK_566`). The app downloads each
issue page in the background, then stores the series, number, publisher, date, cover and every story in
the issue (title, credits, synopsis) in SQLite.

- Browse the covers, search (title, author, series, notes), filter by series, sort by number, date or when added.
- Collections (e.g. *Diabolik Magnum*) list each story with its own credits.
- Your own notes per issue, "download again", delete.
- Books that comicsbox.it doesn't list can be [entered by hand](#issues-entered-by-hand) from a JSON file.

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

## Issues entered by hand

Some books aren't on comicsbox.it, at least not yet (for example *Il grande Diabolik Magnum 2026: Il nemico,
la taglia e lo scontro*). Describe such a book in a JSON file in [`manual/`](manual/) and import it with
`comicdb-admin import`. It's stored like a downloaded issue, so it appears in the list, search and series
filter with its cover, stories and credits, and you can add notes and delete it as usual.

### 1. Write the JSON file

Copy [`manual/GDKMAG_2026.json`](manual/GDKMAG_2026.json) and change it. One file holds one issue
(an object) or several (a list of objects).

| Field | | What |
| --- | --- | --- |
| `code` | required | Your own short ID, e.g. `GDKMAG_2026`. It's stored as `MANUAL_GDKMAG_2026` (the prefix is added). Letters, digits, `_ . -`. Importing the same code again replaces the issue. |
| `series` | required | Series name. Use the exact spelling of an existing series to group them together (e.g. `Il grande Diabolik`). |
| `number` | | Issue number, as text (`"13"`, `"2026"`). Numbers sort numerically. |
| `subtitle` | | Title of the volume. |
| `publisher` | | e.g. `Astorina`. |
| `date_raw` | | The date as shown, e.g. `"23 Maggio 2026"` or `"Giugno 2025"`. |
| `date` | | ISO date for sorting (`"2026-05-01"`). Left out, it's read from `date_raw` (Italian month + year → first of the month, like comicsbox issues). |
| `url` | | Where the information comes from (publisher page). Shown as "source ↗". |
| `cover_url` | | http(s) link to the cover image (jpg/png/gif/webp). Downloaded on import as `covers/MANUAL_<code>.<ext>`. Left out on a re-import, the old cover stays. |
| `cover_artist` | | Shown under the cover. |
| `description` | | The volume's text (synopsis, format, extras). Searchable. |
| `stories` | | List of stories, in order. A volume with more than one story shows as a collection. |

Each story:

| Field | | What |
| --- | --- | --- |
| `title` | required | Story title. |
| `serie` | | The series the story first appeared in (e.g. `Il grande Diabolik`). Defaults to the issue's `series`. |
| `credits` | | List of `{"name": "...", "role": "..."}`. Use the roles comicsbox uses (`script`, `art`, `inks`, `colors`, …) and the same spelling of names, so a search by author finds everything. |
| `synopsis` | | Text about the story. |
| `pages` | | Number of pages. |

Unknown fields are an error, so typos don't go unnoticed.

### 2. Import it

Locally: `uv run comicdb-admin import manual/GDKMAG_2026.json`

On hub (the container doesn't contain `manual/`, so the file goes in through stdin):

```sh
cd ~/git/github/comicsDb && git pull --ff-only
docker compose exec -T comicdb comicdb-admin import < manual/GDKMAG_2026.json
```

It prints `imported MANUAL_GDKMAG_2026: …` or, per failing issue, `!! code: reason` (and exits with 1).

### Changing or removing it

- **Change:** edit the JSON and import it again. Your notes and the date it was added stay.
- **Remove:** "Delete" on the issue page, as for any issue.
- **"Download again"** isn't offered for these issues: there's nothing on comicsbox.it to download.
  `MANUAL_…` codes pasted into *Add* are rejected for the same reason.
- **If comicsbox.it lists the book later:** add its comicsbox link normally, check it, then delete the `MANUAL_` copy.

The JSON files in `manual/` are the source of these issues; keep them in git. (The nightly backup has the
database too.)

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
