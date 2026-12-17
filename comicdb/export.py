"""Export to Obsidian: a zip with the same layout the old R script wrote into the vault.

    Bibliothek/<serie>/<title>_<vol>.md      one note per story, only YAML front matter
    Bibliothek/images/cover/<CODE>.jpg       covers, linked from the notes' `image` property

Unzip it into the vault's parent folder ("projekte"); notes with the same name are replaced.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from pathlib import Path

import yaml

ROOT = "Bibliothek"


def _safe(name: str) -> str:
    name = re.sub(r'[/\\\x00-\x1f]', "-", name).strip().strip(".")
    return name or "untitled"


def story_properties(issue: dict, story: dict) -> dict:
    props: dict = {
        "serie": story["serie"],
        "series": issue["series"],
        "collection": issue["subtitle"] if len(issue["stories"]) > 1 else "",
        "title": story["title"],
        "vol": issue["number"],
        "date": date.fromisoformat(issue["date"]) if issue["date"] else issue["date_raw"],
        "editor": issue["publisher"],
        "url": issue["url"],
    }
    if issue["cover_file"]:
        props["image"] = f"{ROOT}/images/cover/{issue['cover_file']}"
    # script, script 2, art, art 2 … like the R version
    seen: dict[str, int] = {}
    for credit in story["credits"]:
        role = credit["role"] or "credit"
        seen[role] = seen.get(role, 0) + 1
        props[role if seen[role] == 1 else f"{role} {seen[role]}"] = credit["name"]
    if story["pages"]:
        props["pages"] = story["pages"]
    if issue["notes"]:
        props["notes"] = issue["notes"]
    return props


def note(props: dict) -> str:
    front = yaml.safe_dump(props, allow_unicode=True, sort_keys=False, width=1000)
    return f"---\n{front}---\n"


def build_zip(issues: list[dict], covers: Path) -> bytes:
    buf = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for issue in issues:
            for story in issue["stories"]:
                base = f"{ROOT}/{_safe(story['serie'])}/{_safe(story['title'])}_{_safe(issue['number'])}"
                path, n = f"{base}.md", 2
                while path in used:
                    path, n = f"{base} ({n}).md", n + 1
                used.add(path)
                z.writestr(path, note(story_properties(issue, story)))
            cover = issue["cover_file"] and covers / issue["cover_file"]
            if cover and cover.exists():
                z.write(cover, f"{ROOT}/images/cover/{issue['cover_file']}")
    return buf.getvalue()
