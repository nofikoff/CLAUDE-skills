"""serp_file — the one reader and writer of search-results snapshots, docs/_local/seo/serp/*.json.

The schema: ../references/contract.md §Layout; why the city is confirmed by the footer label: ADR-016 of ~/.claude.
A finding is (field, reason); field None is the whole file. The module prints nothing.
"""
import base64
import datetime
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SNAPSHOT_DIR = "docs/_local/seo/serp"
SOURCE = "serp-browser"
DATE = r"\d{4}-\d{2}-\d{2}"
GEO = r"[a-z0-9]+(?:_[a-z0-9]+)*"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
NAME = re.compile(rf"({DATE})-({GEO})-({SLUG})\.json")
LANG = re.compile(r"[a-z]{2}")
NAME_RULE = "имя не по шаблону YYYY-MM-DD-<geo>-<query-slug>.json"

# The footer label Google prints when the place came from the device, per interface language (measured 2026-10-11
# in 008, retired b20f226; `en` from Google's help page). A language missing here stops the mode.
DEVICE_LABELS = {"en": "From your device", "uk": "З вашого пристрою", "ru": "С вашего устройства"}
# The footer control that re-reads the device location; `en` is not measured yet.
UPDATE_LABELS = {"en": "Update location", "uk": "Оновити місцезнаходження", "ru": "Обновить"}

SLUG_BASE_MAX = 60
TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ґ": "g", "д": "d", "е": "e", "є": "ye", "ё": "yo", "ж": "zh",
    "з": "z", "и": "i", "і": "i", "ї": "yi", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh",
    "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya", "'": "", "’": "", "ʼ": "",
}

Finding = Tuple[Optional[str], str]


class Snapshot:
    def __init__(self, path: Path):
        self.path = path
        self.data: Optional[Dict[str, Any]] = None
        self.findings: List[Finding] = []
        self.partial_depth: Optional[int] = None


def slug(lang: str, query: str) -> str:
    """`<query-slug>`: readable transliteration plus a hash of language and query — one text in two languages is two results pages."""
    base = "".join(TRANSLIT.get(ch, ch) for ch in query.lower())
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:SLUG_BASE_MAX].strip("-") or "q"
    digest = hashlib.sha1(f"{lang}\n{query}".encode("utf-8")).hexdigest()[:6]
    return f"{base}-{digest}"


def rel_name(date: datetime.date, geo: str, lang: str, query: str) -> str:
    return f"{SNAPSHOT_DIR}/{date.isoformat()}-{geo}-{slug(lang, query)}.json"


def key(item: Dict[str, Any]) -> str:
    """Overlap key of a result: the address as the results page shows it, `…` where it is cut (ADR-042); a
    non-address cite keys on the title."""
    url = str(item.get("display_url") or "").strip()
    if re.match(r"https?://", url, re.IGNORECASE):
        k = re.sub(r"^https?://(www\.)?", "", url.lower())
        k = re.sub(r"\s*›\s*", "/", k).replace("...", "…")
        return re.sub(r"\s+", "", k).rstrip("/")
    return "title:" + " ".join(str(item.get("title") or "").split()).lower()


def same(a: str, b: str) -> bool:
    """One result under two keys: Google cites one page as `host › ...` on one results page and with its full
    breadcrumb on another (example.com acceptance, 2026-10-11), so `…` stands for whatever the cut hid."""
    if a == b:
        return True
    if a.startswith("title:") or b.startswith("title:"):
        return False
    return any("…" in p and re.fullmatch(re.escape(p).replace("…", ".+"), q) for p, q in ((a, b), (b, a)))


def shared(a: List[str], b: List[str]) -> int:
    """Results of `a` that appear in `b`, each result of `b` matched at most once."""
    left = list(b)
    count = 0
    for k in a:
        hit = next((i for i, other in enumerate(left) if same(k, other)), None)
        if hit is not None:
            left.pop(hit)
            count += 1
    return count


def place(footer: str, label: str) -> str:
    """The place the footer names before the device label."""
    i = footer.find(label)
    return footer[:i].strip().rstrip("-–—·").strip() if i >= 0 else ""


def device_point(cookie: Any) -> Optional[Tuple[float, float]]:
    """The point Google holds for the browser, from its `UULE` cookie (ADR-024); None for any other shape."""
    if not (isinstance(cookie, str) and cookie.startswith("j+")):
        return None
    try:
        body = json.loads(base64.b64decode(cookie[2:], validate=True))
    except ValueError:
        return None
    point = body[4] if isinstance(body, list) and len(body) > 4 else None
    if not (isinstance(point, list) and len(point) == 2 and all(_int(v) for v in point)):
        return None
    return point[0] / 1e7, point[1] / 1e7


def same_place(a: str, b: str) -> bool:
    """One place, with or without the notice Google may print before it, in the language of the results page
    («Результаты не персонализированы …»), so the notice needs no dictionary."""
    short, long = sorted((a, b), key=len)
    return bool(short) and (long == short or long.endswith(" " + short))


def foreign_snapshot(root: Path, geo: str, lat: float, lng: float, place_text: str) -> Optional[Path]:
    """A clean snapshot of another point that names this place: the footer writes the place in the language of the
    results page and domain.md in latin, so the only thing to compare it with is what other geographies showed."""
    for path, data in _clean_snapshots(root):
        if data["geo"] != geo and (data["lat"], data["lng"]) != (lat, lng) and same_place(data["location_place"], place_text):
            return path
    return None


def own_snapshot(root: Path, lat: float, lng: float, lang: str, place_text: str) -> Optional[Path]:
    """A clean snapshot taken at this point in this language that names this place — the footer then names the
    geography's own place (ADR-027); the language matters because Google writes the place in it (ADR-058)."""
    for path, data in _clean_snapshots(root):
        if (data["lat"], data["lng"]) == (lat, lng) and data["lang"] == lang and same_place(data["location_place"], place_text):
            return path
    return None


def point_snapshot(root: Path, lat: float, lng: float, lang: str) -> Optional[Tuple[Path, str]]:
    """The newest clean snapshot taken at this point in this language and the place it named — None for a point never
    collected in it (ADR-035, ADR-058)."""
    found = None
    for path, data in _clean_snapshots(root):
        if (data["lat"], data["lng"]) == (lat, lng) and data["lang"] == lang:
            found = (path, data["location_place"])
    return found


def _clean_snapshots(root: Path):
    directory = root / SNAPSHOT_DIR
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        snap = read(path)
        if snap.data is not None and not snap.findings:
            yield path, snap.data


def read(path: Path) -> Snapshot:
    snap = Snapshot(path)
    m = NAME.fullmatch(path.name)
    name_date = _date(m.group(1)) if m else None
    if not (m and name_date):
        snap.findings.append((None, NAME_RULE))
        return snap
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))
    except UnicodeDecodeError:
        snap.findings.append((None, "нечитаем: не UTF-8"))
        return snap
    except OSError as e:
        snap.findings.append((None, f"нечитаем: {e.strerror or e}"))
        return snap
    except ValueError:
        snap.findings.append((None, "нечитаем: не JSON"))
        return snap
    if not isinstance(data, dict):
        snap.findings.append((None, "нечитаем: не JSON-объект"))
        return snap
    snap.data = data
    snap.findings = validate(data, name_date, m.group(2), m.group(3))
    if data.get("partial") is True and _int(data.get("depth")):
        snap.partial_depth = data["depth"]
    return snap


def validate(data: Dict[str, Any], name_date: datetime.date, name_geo: str, name_slug: str) -> List[Finding]:
    found: List[Finding] = []
    if data.get("source") != SOURCE:
        found.append(("source", "не serp-browser"))
    stamp = _datetime(data.get("fetched_at"))
    if stamp is None:
        found.append(("fetched_at", "нет даты и времени с поясом"))
    elif stamp.date() != name_date:
        found.append(("fetched_at", "дата не совпадает с именем"))
    if data.get("geo") != name_geo:
        found.append(("geo", "не совпадает с именем"))
    lang, query = data.get("lang"), data.get("query")
    if not (isinstance(lang, str) and LANG.fullmatch(lang)):
        found.append(("lang", "не код ISO 639-1"))
    if not (isinstance(query, str) and query.strip()):
        found.append(("query", "пусто"))
    elif isinstance(lang, str) and slug(lang, query) != name_slug:
        found.append(("query", "не совпадает с именем"))
    for field, limit, reason in (("lat", 90, "не широта"), ("lng", 180, "не долгота")):
        if not (_number(data.get(field)) and abs(data[field]) <= limit):
            found.append((field, reason))
    if not (isinstance(lang, str) and DEVICE_LABELS.get(lang) and data.get("location_label") == DEVICE_LABELS[lang]):
        found.append(("location_label", "не метка места с устройства"))
    if not isinstance(data.get("location_place"), str):
        found.append(("location_place", "не строка"))
    found += _organic(data)
    for field in ("suggestions", "paa"):
        value = data.get(field)
        if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            found.append((field, "не список строк"))
    if "partial" in data:
        if not isinstance(data["partial"], bool):
            found.append(("partial", "не true/false"))
        elif data["partial"] and not _int(data.get("depth")):
            found.append(("partial", "нет целого depth"))
    return found


def _organic(data: Dict[str, Any]) -> List[Finding]:
    organic = data.get("organic")
    if not isinstance(organic, list):
        return [("organic", "не список")]
    found: List[Finding] = []
    for i, item in enumerate(organic, 1):
        if not isinstance(item, dict):
            found.append(("organic", f"результат {i}: не объект"))
            continue
        if item.get("position") != i or not _int(item.get("position")):
            found.append(("organic", f"результат {i}: position не {i}"))
        if not (isinstance(item.get("title"), str) and item["title"].strip()):
            found.append(("organic", f"результат {i}: пустой title"))
        for field in ("display_url", "snippet"):
            if not isinstance(item.get(field), str):
                found.append(("organic", f"результат {i}: {field} не строка"))
    depth = data.get("depth")
    if not (_int(depth) and depth == len(organic)):
        found.append(("depth", "не равен числу результатов"))
    elif depth < 1:
        found.append(("depth", "нет результатов"))
    return found


def reusable(root: Path, today: datetime.date, geo: str, lang: str, query: str, lat: float, lng: float) -> Optional[Path]:
    """Today's snapshot of this query, clean and taken at these coordinates — or None (agreed in 008, retired b20f226)."""
    path = root / rel_name(today, geo, lang, query)
    if not path.is_file():
        return None
    snap = read(path)
    if snap.findings or snap.data is None or snap.data.get("lang") != lang:
        return None
    return path if (snap.data["lat"], snap.data["lng"]) == (lat, lng) else None


def write(root: Path, data: Dict[str, Any]) -> str:
    """Write a validated snapshot whole or not at all; the name comes from its own date, geo, lang and query."""
    stamp = _datetime(data["fetched_at"])
    rel = rel_name(stamp.date(), data["geo"], data["lang"], data["query"])
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return rel


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def _datetime(value: Any) -> Optional[datetime.datetime]:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None
