"""Fixtures of the /seo article mode: a throwaway project whose brief, draft, map, core and snapshot agree.

Not a test module. The default project passes every check of the mode: `make_project(root)` is clean, and a test
spoils one piece of it. `brief_md()` is the brief of the first «да» (an unanswered required interview block, no claims);
`brief_md(answered=True, claims=True)` is the brief `draft_md()` is written against.
"""
import csv
import datetime
import io
import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Optional, Union

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import serp_file  # noqa: E402
from test_seo_status import DOMAIN_OK  # noqa: E402

TODAY = "2026-11-04"
PAGE = "smart-tv"
CLUSTER = "smart-tv"
LANG = "ru"
GEO = "usa"
URL = "/kak-smotret/smart-tv-lg-samsung/"
DRAFT_NAME = "smart-tv-lg-samsung.md"
MAIN_QUERY = "как смотреть русское тв на смарт тв"
PAA_QUESTION = "Как смотреть русское ТВ на Samsung Smart TV?"
SUGGESTION = "как смотреть русское тв на lg smart tv"

SNAPSHOT_REL = serp_file.rel_name(datetime.date(2026, 11, 3), GEO, LANG, MAIN_QUERY)
SNAPSHOT = SNAPSHOT_REL.rsplit("/", 1)[1]

KEYWORD_PLANNER = "Google Keyword Planner, все языки, окт. 2025 – сент. 2026"
CORE_HEADER = ("query", "lang", "geo", "cluster", "intent", "volume", "volume_source", "volume_date", "target_url", "volume_range")
CORE_ROWS = (
    ("обзоры русского тв за границей", LANG, GEO, "obzory", "informational", "unknown", "", "", "", ""),
    (MAIN_QUERY, LANG, GEO, CLUSTER, "informational", "unknown", KEYWORD_PLANNER, "", "", "10–100"),
    ("русское тв на samsung smart tv", LANG, GEO, CLUSTER, "informational", "50", "Google Keyword Planner", "2026-10-01", "", ""),
    ("тв за границей", LANG, GEO, "main", "commercial", "unknown", "", "", "/", ""),
)

MAP_MD = """# Map

## Site
| lang | base_url | kb_prefix | source |
|---|---|---|---|
| ru | https://nx-p.com | /obzory/ /kak-smotret/ | manual 2026-11-01 |

## Pages
| page | kind | parent | cluster | lang | url | status |
|---|---|---|---|---|---|---|
| obzory | hub | | obzory | ru | /obzory/ | published |
| smart-tv | question | obzory | smart-tv | ru | /kak-smotret/smart-tv-lg-samsung/ | planned |
| main | service | | main | ru | / | published |
| expert | expert | | | ru | /o-proekte/ | published |

## Links
| from | to | anchor | lang | reason |
|---|---|---|---|---|
| obzory | smart-tv | как смотреть русское тв на смарт тв | ru | вопрос под обзорной |
| smart-tv | obzory | обзоры | ru | вверх |
| obzory | main | русское тв за границей | ru | к услуге |
| smart-tv | main | русское тв за границей | ru | к услуге |
"""

ANSWER = "LG webOS 2021 года: приложения в каталоге не было, поставил из файла на флешке"
CLAIM_URL = "https://example.org/lg-content-store"
# The primary source of EU law (sankcii-es-rossijskie-kanaly.md of nx-p): a query string that is part of the address, and its Wayback copy.
EUR_LEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:02014R0833-20260424"
EUR_LEX_ARCHIVE = f"https://web.archive.org/web/20261104120000/{EUR_LEX}"
# Acts listed by number (sankcii-es-rossijskie-kanaly.md:261 of nx-p): `2022/350, 2022/879, 2022/2474` is not a phone number.
ACT_ITEM = ("5. [Меморандум Traficom о медиасанкциях](https://www.traficom.fi/files/media/file/Memorandum.pdf), "
            "168292/03.04.05.01/2023 — регламенты 2022/350, 2022/879, 2022/2474. 05.04.2023.")
ACT_QUOTE = "Regulations (EU) 2022/350, 2022/879 and 2022/2474"

BRIEF = """# Brief: smart-tv

**Date:** {date}
**Page:** smart-tv · ru · /kak-smotret/smart-tv-lg-samsung/

## Queries

| query | geo | volume | volume_source | volume_range |
|---|---|---|---|---|
| как смотреть русское тв на смарт тв | usa | unknown | Google Keyword Planner, все языки, окт. 2025 – сент. 2026 | 10–100 |
| русское тв на samsung smart tv | usa | 50 | Google Keyword Planner | |

## Serp

| snapshot | geo | top_promises |
|---|---|---|
| {snapshot} | usa | пошаговая установка приложения на LG и Samsung; список бесплатных приложений |

## Questions

| question | source | answer_in |
|---|---|---|
| Как смотреть русское ТВ на Samsung Smart TV? | paa:{snapshot} | Samsung: установка |
| Как смотреть русское ТВ на смарт ТВ? | core | Samsung: установка |
| Что делать, если приложения нет в каталоге телевизора? | interview:i1 | Если приложения нет в каталоге |

## Links

| to | anchor | lang |
|---|---|---|
| obzory | обзоры | ru |
| main | русское тв за границей | ru |

## Genre

| requirement | source |
|---|---|
| личный опыт автора | .specify/memory/constitution.md, принцип V |

## Form

| part | present | reason |
|---|---|---|
| history | no | хронологии нет: у темы нет событий с датой и источником |
| legal-note | no | |
| description | yes | снимок usa: топ обещает «список бесплатных приложений»; наше — какой способ работает на LG и Samsung |

## Interview

| id | block | required | question | answer | source |
|---|---|---|---|---|---|
| i1 | личный опыт автора | yes | На каком телевизоре вы ставили приложение и что пошло не так? | {answer} | {answer_source} |

## Claims

| id | claim | quote | url | archive | status | checked | via | legal |
|---|---|---|---|---|---|---|---|---|
{claims}
## Images

| id | kind | section | shows | source | file | alt | caption | prompt |
|---|---|---|---|---|---|---|---|---|
"""

CLAIM_ROW = ("| c1 | Приложение есть в каталоге телевизора | «Приложение доступно в каталоге Content Store» | "
             f"{CLAIM_URL} | | confirmed | 2026-11-04 | webfetch | no |\n")

DRAFT = """---
title: "Как смотреть русское телевидение на Smart TV LG и Samsung"
description: "Какой способ работает на LG и Samsung, где каналы закрыты по IP и чем он отличается от списка бесплатных приложений."
slug: smart-tv-lg-samsung
kind: guide
---

Русское телевидение на Smart TV LG и Samsung смотрят через приложение с плейлистом. Какой способ работает на вашей модели, зависит от каталога телевизора.

## Частые вопросы

<details>
<summary><h3>Как смотреть русское ТВ на Samsung Smart TV?</h3></summary>

Через приложение с плейлистом, которое ставится из каталога телевизора. [Установка на Samsung](#samsung-установка).

</details>

<details>
<summary><h3>Как смотреть русское ТВ на смарт ТВ?</h3></summary>

Способ зависит от модели и страны. [Установка на Samsung](#samsung-установка).

</details>

<details>
<summary><h3>Что делать, если приложения нет в каталоге телевизора?</h3></summary>

Приложение ставится из файла. [Что делать, если приложения нет](#если-приложения-нет-в-каталоге).

</details>

## Установка приложения

### Samsung: установка

Каталог телевизора содержит приложение для просмотра <a href="#ist-1">[1]</a>. Подключение каналов описано на странице [русское тв за границей](/). Другие способы за границей собраны в разделе [обзоры](/obzory/).

### Если приложения нет в каталоге

Приложение ставится из файла на флешке: файл копируется на накопитель, накопитель вставляется в телевизор, а установка запускается из меню.

## Ссылки

Все ссылки проверены 4 ноября 2026 года.

<ol>
  <li id="ist-1">Организация. <a href="https://example.org/lg-content-store">Каталог приложений</a>. 04.11.2026.</li>
</ol>
"""


def snapshot_json() -> str:
    organic = [
        {"position": 1, "title": "Русское ТВ на Smart TV", "display_url": "https://tv.example.com › smart",
         "snippet": "Пошаговая установка приложения на LG и Samsung"},
        {"position": 2, "title": "Бесплатные приложения для русского ТВ", "display_url": "https://apps.example.com › free",
         "snippet": "Список бесплатных приложений"},
    ]
    data = {"source": serp_file.SOURCE, "fetched_at": "2026-11-03T21:30:00-05:00", "geo": GEO, "lang": LANG, "query": MAIN_QUERY,
            "lat": 40.7128, "lng": -74.006, "location_label": serp_file.DEVICE_LABELS[LANG], "location_place": "Нью-Йорк, США",
            "depth": len(organic), "organic": organic, "suggestions": [SUGGESTION], "paa": [PAA_QUESTION]}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def core_csv() -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CORE_HEADER)
    writer.writerows(CORE_ROWS)
    return out.getvalue()


def brief_md(answered: bool = False, claims: bool = False, date: str = TODAY) -> str:
    return BRIEF.format(date=date, snapshot=SNAPSHOT, answer=ANSWER if answered else "",
                        answer_source="manual 2026-11-04" if answered else "", claims=CLAIM_ROW if claims else "")


def draft_md() -> str:
    return DRAFT


IMAGE_COLUMNS = ("id", "kind", "section", "shows", "source", "file", "alt", "caption", "prompt")


def image_row(**cells: str) -> str:
    """A row of the brief's Images table: an author's screenshot (evidence) unless a cell says otherwise; append it to `brief_md()`."""
    row = {"id": "i1", "kind": "evidence", "section": "Samsung: установка", "shows": "меню LG", "source": "manual 2026-11-04",
           "file": "/images/smart-tv/lg-menu.webp", "alt": "Меню LG", "caption": "", "prompt": "", **cells}
    return "| " + " | ".join(row[c] for c in IMAGE_COLUMNS) + " |\n"


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def jpeg(exif: bool = False, xmp: bool = False, pad: int = 0) -> bytes:
    """A small JPEG: JFIF, a comment of `pad` bytes, then the APP1 `Exif` segment of a camera or phone when asked (an XMP APP1 is not one), then the scan."""
    def segment(marker: int, data: bytes) -> bytes:
        return bytes([0xFF, marker]) + struct.pack(">H", len(data) + 2) + data
    out = b"\xff\xd8" + segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    if pad:
        out += segment(0xFE, b"x" * pad)
    if xmp:
        out += segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x:xmpmeta/>")
    if exif:
        out += segment(0xE1, b"Exif\x00\x00MM\x00*\x00\x00\x00\x08\x00\x00")
    return out + segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\x34\x56" + b"\xff\xd9"


def png(exif: bool = False, pad: int = 0) -> bytes:
    """A 1x1 PNG, with a second IDAT of `pad` bytes before the `eXIf` chunk when asked (the chunk may follow the image data)."""
    header = _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    data = _png_chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00")) + (_png_chunk(b"IDAT", b"\x00" * pad) if pad else b"")
    meta = _png_chunk(b"eXIf", b"MM\x00*\x00\x00\x00\x08\x00\x00") if exif else b""
    return b"\x89PNG\r\n\x1a\n" + header + data + meta + _png_chunk(b"IEND", b"")


def webp(exif: bool = False, pad: int = 0) -> bytes:
    """A lossy WebP container, with a second chunk of `pad` bytes before the `EXIF` chunk when asked."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return kind + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")
    body = b"WEBP" + chunk(b"VP8 ", b"\x00" * 10) + (chunk(b"ICCP", b"\x00" * pad) if pad else b"")
    body += chunk(b"EXIF", b"MM\x00*\x00\x00\x00\x08\x00") if exif else b""
    return b"RIFF" + struct.pack("<I", len(body)) + body


def write(root: Path, rel: str, text: Union[str, bytes]) -> Path:
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def make_project(root: Path, brief: Optional[str] = None, draft: Optional[str] = None, deny: Optional[str] = "") -> Path:
    """Domain, core, map, one snapshot and `deny.txt` (None: no such file); a brief and a draft only when given."""
    root = Path(root)
    write(root, "docs/seo/domain.md", DOMAIN_OK)
    write(root, "docs/seo/core.csv", core_csv())
    write(root, "docs/seo/map.md", MAP_MD)
    write(root, SNAPSHOT_REL, snapshot_json())
    if deny is not None:
        write(root, "docs/_local/seo/deny.txt", deny)
    if brief is not None:
        write(root, f"docs/seo/briefs/{CLUSTER}.md", brief)
    if draft is not None:
        write(root, f"docs/seo/drafts/{DRAFT_NAME}", draft)
    return root
