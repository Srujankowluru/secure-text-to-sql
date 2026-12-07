"""Spider files on disk, plus schema text for a SQLite database."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import httpx

ROOT = Path("data/spider")
URLS = [
    "https://drive.usercontent.google.com/download?id=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J&export=download&confirm=t",
]


def schema_text(db_path: str | Path) -> str:
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    finally:
        connection.close()
    parts = []
    for name, ddl in tables:
        parts.append(ddl.strip() if ddl else name)
    return "\n".join(parts)


def locate(root: Path = ROOT) -> Path:
    """Return the directory that contains dev.json and database/."""
    if (root / "dev.json").exists():
        return root
    for candidate in root.rglob("dev.json"):
        if (candidate.parent / "database").is_dir():
            return candidate.parent
    raise FileNotFoundError(f"Spider dev.json not found under {root}")


def database_path(spider: Path, db_id: str) -> Path:
    return spider / "database" / db_id / f"{db_id}.sqlite"


def load_split(spider: Path, name: str) -> list[dict]:
    path = spider / f"{name}.json"
    if name == "train" and not path.exists():
        path = spider / "train_spider.json"
    return json.loads(path.read_text())


def ensure_spider(root: Path = ROOT) -> Path:
    try:
        return locate(root)
    except FileNotFoundError:
        pass
    root.mkdir(parents=True, exist_ok=True)
    archive = root / "spider.zip"
    if not archive.exists() or archive.stat().st_size < 1_000_000:
        last_error = "no url"
        for url in URLS:
            try:
                with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response:
                    response.raise_for_status()
                    with archive.open("wb") as handle:
                        for chunk in response.iter_bytes():
                            handle.write(chunk)
                if archive.stat().st_size > 1_000_000:
                    break
            except httpx.HTTPError as exc:
                last_error = str(exc)
        else:
            raise FileNotFoundError(f"could not download Spider ({last_error})")
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(root)
    return locate(root)
