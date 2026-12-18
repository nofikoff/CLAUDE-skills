#!/usr/bin/env python3
"""seo_core — the CLI of the /seo core mode: hand out the serp-browser collector under the daily load limit, judge
and save its answer, compare two queries' TOP10, check a core draft and diff it against the written file.

Rules: ../references/contract.md §Layout, §Core CSV, §Source contract; output formats are pinned by
../tests/test_seo_core.py.

Usage: seo_core.py collect-code --query Q --geo G --lang L [--suggest] [--pause S] [--root DIR] [--today D]
       seo_core.py save - [--root DIR] [--today D]
       seo_core.py overlap --geo G --lang L Q1 Q2 [Q ...] [--root DIR] [--today D]
       seo_core.py check [FILE | -] [--root DIR] [--today D]
       seo_core.py diff - [--root DIR] [--today D]
Exit codes: collect-code — 0 code printed · 1 today's snapshot exists · 2 input or usage · 3 daily limit reached;
save — 0 written · 2 not a collector answer · 3 CAPTCHA · 4 place not from the device or another geography's · 5 results not recognized;
overlap, diff — 0 printed · 2 missing input; check — 0 clean · 1 findings · 2 missing input.
"""
import argparse
import csv
import datetime
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import core_file
import domain_file
import map_file
import serp_file
from seo_status import find_root, iso_date

LOADS_PER_DAY = 40
PAUSE_SECONDS = 15.0
OVERLAP_THRESHOLD = 3
DEPTH = 10
SETTLE_MS = 2500

LOADS_DIR = "docs/_local/seo/loads"
LOAD_COLUMNS = ("issued_at", "geo", "lang", "query")
COLLECTOR = Path(__file__).resolve().parent / "serp_collect.js"
MARKER = "/*PARAMS*/null"
DRAFT = "черновик"
ANSWER_FIELDS = ("status", "query", "geo", "lang", "lat", "lng", "footer", "location_cookie", "organic", "suggestions", "paa")
POINT_TOLERANCE = 0.01

Key = Tuple[str, str, str]


class Refusal(Exception):
    """An input the command cannot work from; the message names what to fix."""


class Stop(Exception):
    def __init__(self, code: int, what: str, ask: str):
        super().__init__(what)
        self.code, self.what, self.ask = code, what, ask


def now() -> datetime.datetime:
    return datetime.datetime.now().astimezone()


def stamp_for(today: datetime.date) -> datetime.datetime:
    """Local now, dated `today`: --today moves the snapshot date, and fetched_at must agree with the name."""
    current = now()
    return current.replace(year=today.year, month=today.month, day=today.day)


def load_domain(root: Path, today: datetime.date) -> domain_file.DomainFile:
    path = root / "docs/seo/domain.md"
    if not path.is_file():
        raise Refusal("нет docs/seo/domain.md — сначала режим `domain`")
    try:
        domain = domain_file.parse(path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        raise Refusal("docs/seo/domain.md нечитаем — сначала режим `domain`")
    domain_file.check(domain, root, today)
    return domain


def place_of(domain: domain_file.DomainFile, geo: str, lang: str) -> Tuple[float, float]:
    geos = domain_file.geographies(domain)
    if geo not in geos:
        raise Refusal(f"географии {geo} нет в domain.md или её строка с нарушением — сначала режим `domain`")
    if lang not in domain_file.langs(domain):
        raise Refusal(f"языка {lang} нет в Languages domain.md — сначала режим `domain`")
    return geos[geo]


# collect-code

def ledger_path(root: Path, today: datetime.date) -> Path:
    return root / LOADS_DIR / f"{today.isoformat()}.csv"


def ledger_rows(path: Path) -> List[Dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def wait_pause(rows: List[Dict[str, str]], pause: float):
    if not rows or pause <= 0:
        return
    try:
        last = datetime.datetime.fromisoformat(rows[-1]["issued_at"])
    except (KeyError, TypeError, ValueError):
        return
    left = pause - (now() - last).total_seconds()
    if left > 0:
        time.sleep(min(left, pause))


def log_load(path: Path, geo: str, lang: str, query: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.is_file()
    with path.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOAD_COLUMNS)
        if fresh:
            w.writeheader()
        w.writerow({"issued_at": now().isoformat(timespec="seconds"), "geo": geo, "lang": lang, "query": query})


def collector_code(params: Dict[str, object]) -> str:
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    source = COLLECTOR.read_text(encoding="utf-8")
    if source.count(MARKER) != 1:
        raise Refusal(f"{COLLECTOR.name}: маркер {MARKER} должен встречаться ровно один раз")
    # ensure_ascii: a JSON literal with every non-ASCII escaped is valid JS whatever the query holds (ADR-043).
    return source.replace(MARKER, json.dumps(params, ensure_ascii=True))


def needs_refresh(root: Path, today: datetime.date, rows: List[Dict[str, str]], geo: str) -> bool:
    """Whether the footer's device label may be another geography's place. A last load left unsaved may have stopped
    on exactly that, and without a new press its retry would read the same place again."""
    # techdebt: docs/techdebt/2026-11-06-seo-serp-device-place-falls-back-to-ip.md
    if not rows or rows[-1].get("geo") != geo:
        return True
    last = rows[-1]
    return not (root / serp_file.rel_name(today, geo, last.get("lang") or "", last.get("query") or "")).is_file()


def collect_code(args, root: Path, today: datetime.date) -> int:
    lat, lng = place_of(load_domain(root, today), args.geo, args.lang)
    hit = serp_file.reusable(root, today, args.geo, args.lang, args.query, lat, lng)
    if hit:
        print(f"снимок есть: {hit.relative_to(root).as_posix()}")
        return 1
    path = ledger_path(root, today)
    rows = ledger_rows(path)
    if len(rows) >= LOADS_PER_DAY:
        print(f"лимит загрузок на сегодня исчерпан: {len(rows)} из {LOADS_PER_DAY} — продолжить завтра", file=sys.stderr)
        return 3
    code = collector_code({
        "query": args.query, "geo": args.geo, "lang": args.lang, "lat": lat, "lng": lng,
        "suggest": args.suggest, "depth": DEPTH, "settle_ms": SETTLE_MS,
        "device_label": serp_file.DEVICE_LABELS.get(args.lang, ""),
        "update_label": serp_file.UPDATE_LABELS.get(args.lang, ""),
        "refresh": needs_refresh(root, today, rows, args.geo),
    })
    wait_pause(rows, args.pause)
    # The load counts once the code is handed out, even if the collector later fails (ADR-040).
    log_load(path, args.geo, args.lang, args.query)
    print(code)
    print(f"загрузка {len(rows) + 1} из {LOADS_PER_DAY}", file=sys.stderr)
    return 0


# save

def strings(value) -> List[str]:
    out: List[str] = []
    for v in value if isinstance(value, list) else []:
        s = " ".join(str(v).split()) if isinstance(v, str) else ""
        if s and s not in out:
            out.append(s)
    return out


def judge(answer, domain: domain_file.DomainFile, root: Path, today: datetime.date,
          new_place: bool = False) -> Tuple[Dict[str, object], List[str]]:
    """The snapshot to write and the lines `save` adds about the cookie, or a Stop/Refusal — ADR-016, ADR-024, ADR-027,
    ADR-035, ADR-058; outputs pinned by ../tests/test_seo_core.py."""
    if not isinstance(answer, dict) or any(f not in answer for f in ANSWER_FIELDS):
        raise Refusal("ответ сборщика не объект с полями " + ", ".join(ANSWER_FIELDS))
    status, query, geo, lang = answer["status"], answer["query"], answer["geo"], answer["lang"]
    if status not in ("ok", "captcha", "error"):
        raise Refusal(f"неизвестный status ответа сборщика: {status}")
    if not (isinstance(query, str) and query.strip() and isinstance(geo, str) and isinstance(lang, str)):
        raise Refusal("в ответе сборщика нет query, geo или lang")
    lat, lng = place_of(domain, geo, lang)
    if (answer["lat"], answer["lng"]) != (lat, lng):
        raise Refusal(f"координаты ответа не совпадают с domain.md для {geo}")
    who = f"«{query}» {geo} {lang}"
    if status == "captcha":
        raise Stop(3, f"{who} — CAPTCHA", "подождать и повторить позже; собранные снимки сохранены")
    if status == "error":
        raise Stop(5, f"{who} — разметка выдачи не распознана: {answer.get('message') or 'сборщик упал'}",
                   "правка serp_collect.js")
    label = serp_file.DEVICE_LABELS.get(lang)
    if not label:
        raise Stop(4, f"{who} — метка места для языка {lang} неизвестна", "дополнить DEVICE_LABELS в serp_file.py")
    footer = answer["footer"] if isinstance(answer["footer"], str) else ""
    if label not in footer:
        raise Stop(4, f"{who} — город не применился: в подвале «{footer[:160]}»",
                   "проверить, что окно браузера не запрещает геолокацию, и повторить")
    place = serp_file.place(footer, label)
    foreign = serp_file.foreign_snapshot(root, geo, lat, lng, place)
    if foreign:
        raise Stop(4, f"{who} — город не применился: в подвале место другой географии, «{place}», "
                      f"как в {foreign.relative_to(root).as_posix()}",
                   "повторить загрузку: она снова обновит место; если место то же, проверить геолокацию окна браузера")
    notes: List[str] = []
    own = serp_file.own_snapshot(root, lat, lng, lang, place)
    known = None if own else serp_file.point_snapshot(root, lat, lng, lang)
    if new_place and not own:
        notes.append(f"место «{place}» новое для этой точки: принято по слову автора (--new-place)")
        return build(answer, label, place, today, who), notes
    if known:
        # The cookie lags one load behind the footer, so at a point with history it confirms nothing (ADR-035).
        raise Stop(4, f"{who} — город не применился: место «{place}» не встречалось в снимках этой точки, "
                      f"её место — «{known[1]}», как в {known[0].relative_to(root).as_posix()}",
                   "повторить загрузку: она снова обновит место; если Google переименовал место точки и новое верно — "
                   "подтвердить его и повторить save с --new-place")
    point = serp_file.device_point(answer["location_cookie"])
    if point is None:
        notes.append("координаты не подтверждены: cookie UULE нечитаема, сверено только место")
    elif max(abs(point[0] - lat), abs(point[1] - lng)) > POINT_TOLERANCE:
        # UULE keeps Google's last IP guess across loads (ADR-027), so it decides only for a point never collected.
        if not own:
            raise Stop(4, f"{who} — город не применился: Google держит точку {point[0]:.4f}, {point[1]:.4f}, "
                          f"а нужна {lat:.4f}, {lng:.4f}, и место «{place}» не встречалось в снимках этой точки",
                       "повторить загрузку: она снова обновит место; если точка та же, проверить геолокацию окна браузера")
        notes.append(f"cookie UULE держит точку {point[0]:.4f}, {point[1]:.4f}, а не {lat:.4f}, {lng:.4f}: "
                     f"место подтверждено подвалом, как в {own.relative_to(root).as_posix()}")
    return build(answer, label, place, today, who), notes


def build(answer, label: str, place: str, today: datetime.date, who: str) -> Dict[str, object]:
    """The snapshot of an answer whose place `judge` accepted."""
    geo, lang, query = answer["geo"], answer["lang"], answer["query"]
    lat, lng = answer["lat"], answer["lng"]
    organic = []
    for item in answer["organic"] if isinstance(answer["organic"], list) else []:
        title = " ".join(str(item.get("title") or "").split()) if isinstance(item, dict) else ""
        if not title:
            continue
        organic.append({"position": len(organic) + 1, "title": title,
                        "display_url": " ".join(str(item.get("display_url") or "").split()),
                        "snippet": " ".join(str(item.get("snippet") or "").split())})
        if len(organic) >= DEPTH:
            break
    if not organic:
        raise Stop(5, f"{who} — разметка выдачи не распознана: ни одного результата", "правка serp_collect.js")
    return {
        "source": serp_file.SOURCE, "fetched_at": stamp_for(today).isoformat(timespec="seconds"),
        "geo": geo, "lang": lang, "query": query, "lat": lat, "lng": lng,
        "location_label": label, "location_place": place,
        "depth": len(organic), "organic": organic,
        # A `[data-q]` repeating the query itself is not a question (measured on the live page, 2026-10-11).
        "suggestions": strings(answer["suggestions"]),
        "paa": [q for q in strings(answer["paa"]) if q.casefold() != query.strip().casefold()],
    }


def save(args, root: Path, today: datetime.date) -> int:
    try:
        answer = json.loads(sys.stdin.read())
    except ValueError:
        raise Refusal("ответ сборщика не JSON")
    snapshot, notes = judge(answer, load_domain(root, today), root, today, new_place=args.new_place)
    found = serp_file.validate(snapshot, today, snapshot["geo"], serp_file.slug(snapshot["lang"], snapshot["query"]))
    if found:
        raise Refusal("снимок не прошёл проверку: " + "; ".join(f"{f or 'файл'} — {r}" for f, r in found))
    rel = serp_file.write(root, snapshot)
    print(f"снимок: {rel}")
    print(f"место: {snapshot['location_place']} — {snapshot['location_label']}")
    print(f"результатов: {snapshot['depth']}, подсказок: {len(snapshot['suggestions'])}, вопросов: {len(snapshot['paa'])}")
    for note in notes:
        print(note)
    return 0


# overlap

def overlap(args, root: Path, today: datetime.date) -> int:
    keys: Dict[str, Tuple[List[str], int]] = {}
    for query in args.queries:
        path = root / serp_file.rel_name(today, args.geo, args.lang, query)
        snap = serp_file.read(path) if path.is_file() else None
        if snap is None or snap.findings or snap.data is None:
            raise Refusal(f"нет сегодняшнего снимка: «{query}» {args.geo} {args.lang}")
        keys[query] = ([serp_file.key(o) for o in snap.data["organic"]], snap.data["depth"])
    out = []
    for i, a in enumerate(args.queries):
        for b in args.queries[i + 1:]:
            shared = serp_file.shared(keys[a][0], keys[b][0])
            verdict = "один кластер" if shared >= OVERLAP_THRESHOLD else "два кластера"
            out.append(f"«{a}» × «{b}»: общих {shared} из {min(keys[a][1], keys[b][1])} — {verdict}")
    print("\n".join(out))
    return 0


# check

def draft_findings(core: core_file.Core, domain: domain_file.DomainFile) -> List[Tuple[int, Optional[str], str]]:
    """core_file rules plus what only the domain knows: tracked language, tracked geography, one row per key."""
    found = list(core.findings)
    langs, geos = domain_file.langs(domain), domain_file.geographies(domain)
    seen: Set[Key] = set()
    for line, v in core.records:
        if v["lang"] and v["lang"] not in langs:
            found.append((line, "lang", "нет в Languages"))
        if v["geo"] and v["geo"] not in geos:
            found.append((line, "geo", "нет в Geography"))
        key = (v["query"], v["lang"], v["geo"])
        if v["query"] and key in seen:
            found.append((line, "query", "повтор"))
        seen.add(key)
    return found


def read_draft(source: str, root: Path) -> Tuple[str, str]:
    if source == "-":
        return sys.stdin.read(), DRAFT
    path = root / source
    if not path.is_file():
        raise Refusal(f"нет {source}")
    return path.read_bytes().decode("utf-8-sig"), source


def check(args, root: Path, today: datetime.date) -> int:
    domain = load_domain(root, today)
    text, label = read_draft(args.file, root)
    core = core_file.parse(text)
    found = draft_findings(core, domain)
    print(f"строк: {core.rows}, кластеров: {len(core.clusters)}")
    for line, field, reason in sorted(found, key=lambda f: (f[0], f[1] or "", f[2])):
        print(label + (f":{line}" if line else "") + (f" {field}" if field else "") + f" — {reason}")
    return 1 if found else 0


# diff

def by_key(core: core_file.Core) -> Dict[Key, Dict[str, str]]:
    rows: Dict[Key, Dict[str, str]] = {}
    for _, v in core.records:
        rows.setdefault((v["query"], v["lang"], v["geo"]), v)
    return rows


def map_pages(root: Path) -> Dict[Tuple[str, str], str]:
    """(cluster, lang) → page of map.md, for naming what a vanished cluster would orphan."""
    path = root / map_file.REL
    if not path.is_file():
        return {}
    try:
        m = map_file.parse(path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        return {}
    section = m.sections.get("Pages")
    return {(r.cells.get("cluster", ""), r.cells.get("lang", "")): r.cells.get("page", "")
            for r in (section.rows if section else []) if r.cells.get("cluster")}


def diff(args, root: Path, today: datetime.date) -> int:
    path = root / core_file.REL
    if not path.is_file():
        raise Refusal(f"нет {core_file.REL} — сравнивать не с чем")
    old = by_key(core_file.read(root))
    new = by_key(core_file.parse(sys.stdin.read()))
    show = lambda k: f"«{k[0]}» {k[1]} {k[2]}"  # noqa: E731
    out: List[str] = []
    for k in new:
        if k not in old:
            out.append(f"  + строка: {show(k)} → {new[k]['cluster']}")
    for k in old:
        if k not in new:
            out.append(f"  - строка: {show(k)} ({old[k]['cluster']})")
    for k in new:
        if k not in old:
            continue
        a, b = old[k], new[k]
        changes = [f"{c} {a[c] or '—'} → {b[c] or '—'}" for c in core_file.COLUMNS[3:] if a[c] != b[c] and c != "volume_date"]
        if changes:
            out.append(f"  ~ строка: {show(k)}: " + "; ".join(changes))
        if a["volume"] == b["volume"] and a["volume"] != "unknown" and a["volume_date"] != b["volume_date"]:
            out.append(f"  ! дата частоты изменена при том же числе: {show(k)} {a['volume_date']} → {b['volume_date']}")
    old_clusters = {(v["cluster"], v["lang"]) for v in old.values()}
    new_clusters = {(v["cluster"], v["lang"]) for v in new.values()}
    pages = map_pages(root)
    for c in sorted(new_clusters - old_clusters):
        out.append(f"  + кластер: {c[0]} ({c[1]})")
    for c in sorted(old_clusters - new_clusters):
        ref = f" — в map.md: {pages[c]}" if c in pages else ""
        out.append(f"  ? кластер исчез: {c[0]} ({c[1]}){ref}")
    print(f"Разница с {core_file.REL}:")
    print("\n".join(out) if out else "  изменений нет")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="CLI of the /seo core mode.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    common.add_argument("--today", type=iso_date, help="date of snapshots and the load ledger; default: local today")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect-code", parents=[common], help="print the collector for one query under the daily limit")
    c.add_argument("--query", required=True)
    c.add_argument("--geo", required=True)
    c.add_argument("--lang", required=True)
    c.add_argument("--suggest", action="store_true", help="also read search suggestions for the query text (seeds)")
    c.add_argument("--pause", type=float, default=PAUSE_SECONDS, help="seconds since the previous load before this one")
    s = sub.add_parser("save", parents=[common], help="judge the collector's answer from stdin and write the snapshot")
    s.add_argument("input", choices=["-"])
    s.add_argument("--new-place", action="store_true",
                   help="the author confirmed the footer's place as this point's new place (ADR-035)")
    o = sub.add_parser("overlap", parents=[common], help="shared TOP10 keys of today's snapshots, pair by pair")
    o.add_argument("--geo", required=True)
    o.add_argument("--lang", required=True)
    o.add_argument("queries", nargs="+")
    k = sub.add_parser("check", parents=[common], help="check a core draft or the written core.csv")
    k.add_argument("file", nargs="?", default=core_file.REL, help="path from the project root, or - for stdin")
    d = sub.add_parser("diff", parents=[common], help="difference of a draft from stdin against the written core.csv")
    d.add_argument("input", choices=["-"])
    args = ap.parse_args(argv)
    if args.command == "overlap" and len(args.queries) < 2:
        ap.error("overlap: нужно хотя бы два запроса")
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    today = args.today or datetime.date.today()
    run = {"collect-code": collect_code, "save": save, "overlap": overlap, "check": check, "diff": diff}[args.command]
    try:
        return run(args, root, today)
    except Refusal as e:
        print(str(e), file=sys.stderr)
        return 2
    except Stop as e:
        print(f"остановка: {e.what}\nнужно от автора: {e.ask}", file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
