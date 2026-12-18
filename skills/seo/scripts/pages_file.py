"""pages_file — the one reader and writer of crawl page facts, docs/_local/seo/site/YYYY-MM-DD-pages.csv.

Written by site_crawl.py in the same pass as the links snapshot (ADR-061); the schema: ../references/contract.md §Layout.
A finding is (line, field, reason); line 0 is the whole file. The module prints nothing.
"""
import csv
import datetime
import io
import os
import re
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SNAPSHOT_DIR = "docs/_local/seo/site"
SOURCE = "site-crawl"
COLUMNS = ("source", "fetched_at", "geo", "lang", "url", "http_status", "og_image", "og_image_status",
           "og_image_type", "og_image_width", "og_image_height", "og_image_location")
NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-pages\.csv")
NAME_RULE = "имя не по шаблону YYYY-MM-DD-pages.csv"
ABSOLUTE = re.compile(r"https?://[^\s/]+(/\S*)?", re.IGNORECASE)
STATUS = re.compile(r"\d{3}|error")
COUNT = re.compile(r"\d+")

Finding = Tuple[int, Optional[str], str]


class PagesSnapshot:
    def __init__(self, path: Path):
        self.path = path
        self.rows: List[Dict[str, str]] = []
        self.findings: List[Finding] = []


def rel_name(date: datetime.date) -> str:
    return f"{SNAPSHOT_DIR}/{date.isoformat()}-pages.csv"


def read(path: Path) -> PagesSnapshot:
    snap = PagesSnapshot(path)
    m = NAME.fullmatch(path.name)
    if not (m and _date(m.group(1))):
        snap.findings.append((0, None, NAME_RULE))
        return snap
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        snap.findings.append((0, None, "нечитаем: не UTF-8"))
        return snap
    except OSError as e:
        snap.findings.append((0, None, f"нечитаем: {e.strerror or e}"))
        return snap
    try:
        reader = csv.DictReader(io.StringIO(text, newline=""))
        columns = [c.strip() for c in reader.fieldnames or []]
        missing = [c for c in COLUMNS if c not in columns]
        if missing:
            snap.findings += [(0, c, "нет колонки") for c in missing]
            return snap
        reader.fieldnames = columns
        for row in reader:
            v = {c: (row.get(c) or "").strip() for c in COLUMNS}
            snap.findings += _check(reader.line_num, v)
            snap.rows.append(v)
    except csv.Error as e:
        snap.findings.append((0, None, f"нечитаем: {e}"))
    return snap


def _check(line: int, v: Dict[str, str]) -> List[Finding]:
    found: List[Finding] = []
    if v["source"] != SOURCE:
        found.append((line, "source", "не site-crawl"))
    if _datetime(v["fetched_at"]) is None:
        found.append((line, "fetched_at", "нет даты и времени с поясом"))
    if v["http_status"] != "200":
        found.append((line, "http_status", "не 200"))
    if not ABSOLUTE.fullmatch(v["url"]):
        found.append((line, "url", "не абсолютный адрес http(s)"))
    for col in ("og_image", "og_image_location"):
        if v[col] and not ABSOLUTE.fullmatch(v[col]):
            found.append((line, col, "не абсолютный адрес http(s)"))
    if v["og_image_status"] and not STATUS.fullmatch(v["og_image_status"]):
        found.append((line, "og_image_status", "не код ответа, error или пусто"))
    for col in ("og_image_width", "og_image_height"):
        if v[col] and not COUNT.fullmatch(v[col]):
            found.append((line, col, "не целое или пусто"))
    return found


def write(root: Path, date: datetime.date, rows: List[Dict[str, str]]) -> str:
    """The whole file in one replace, so a reader never sees half of it."""
    rel = rel_name(date)
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".csv")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return rel


def _date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def _datetime(text: str) -> Optional[datetime.datetime]:
    try:
        stamp = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None
