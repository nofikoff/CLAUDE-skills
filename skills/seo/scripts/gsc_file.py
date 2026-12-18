"""gsc_file — the one reader and writer of Search Console snapshots, docs/_local/seo/gsc/YYYY-MM-DD-<site>.csv.

The schema: ../references/contract.md §Layout. A finding is (line, field, reason); line 0 is the whole file.
The module prints nothing.
"""
import csv
import datetime
import io
import os
import re
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SNAPSHOT_DIR = "docs/_local/seo/gsc"
SOURCE = "gsc"
COLUMNS = ("source", "fetched_at", "geo", "lang", "query", "page", "clicks", "impressions", "position", "start_date",
           "end_date")
NAME = re.compile(r"(\d{4}-\d{2}-\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)\.csv")
NAME_RULE = "имя не по шаблону YYYY-MM-DD-<site>.csv"
COUNT = re.compile(r"\d+")
NUMBER = re.compile(r"\d+(?:\.\d+)?")

Finding = Tuple[int, Optional[str], str]


class GscSnapshot:
    def __init__(self, path: Path):
        self.path = path
        self.rows: List[Dict[str, str]] = []
        self.findings: List[Finding] = []


def site_slug(site_url: str) -> str:
    """`<site>`: the property's host without `sc-domain:`, scheme or `www.`, dots as dashes."""
    host = re.sub(r"^sc-domain:", "", site_url.strip().lower())
    host = re.sub(r"^[a-z]+://", "", host).split("/")[0].split(":")[0]
    host = re.sub(r"^www\.", "", host)
    return re.sub(r"[^a-z0-9]+", "-", host).strip("-")


def rel_name(date: datetime.date, site_url: str) -> str:
    return f"{SNAPSHOT_DIR}/{date.isoformat()}-{site_slug(site_url)}.csv"


def read(path: Path) -> GscSnapshot:
    snap = GscSnapshot(path)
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
        found.append((line, "source", "не gsc"))
    if _datetime(v["fetched_at"]) is None:
        found.append((line, "fetched_at", "нет даты и времени с поясом"))
    for col in ("geo", "lang"):
        if v[col]:
            found.append((line, col, "не пусто"))
    if not v["query"]:
        found.append((line, "query", "пусто"))
    for col in ("clicks", "impressions"):
        if not COUNT.fullmatch(v[col]):
            found.append((line, col, "не неотрицательное целое"))
    if not (NUMBER.fullmatch(v["position"]) and float(v["position"]) >= 1):
        found.append((line, "position", "не число ≥ 1"))
    start, end = _date(v["start_date"]), _date(v["end_date"])
    for col, value in (("start_date", start), ("end_date", end)):
        if value is None:
            found.append((line, col, "не дата"))
    if start and end and start > end:
        found.append((line, "start_date", "позже end_date"))
    return found


def write(root: Path, date: datetime.date, site_url: str, rows: List[Dict[str, str]]) -> str:
    """The whole snapshot in one replace: a failure on any page of the answer leaves no file (contract.md §Layout)."""
    rel = rel_name(date, site_url)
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
