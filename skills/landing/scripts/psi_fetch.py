#!/usr/bin/env python3
"""psi_fetch — the `psi` source of /landing: one PageSpeed Insights response for one page, language and strategy.

Source rules: ../references/contract.md §Sources; file name: §Layout. The key travels in the X-goog-api-key header,
never in the request URL, which urllib copies into its exceptions; whatever the API echoes back is cut out of the saved
response and of every printed message as a second line of defence.

Usage: psi_fetch.py --url URL --page PAGE --lang LANG --strategy mobile|desktop [--root DIR] [--today YYYY-MM-DD]
Exit codes: 0 written · 2 usage error · 3 stopped, nothing written · 4 no usable key.
The key file: $CLAUDE_PSI_KEY_FILE, else ~/.claude/.psi-key — the key on one line, never under a project's docs/.
"""
import argparse
import datetime
import http.client
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

from landing_status import find_root, iso_date

API_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
TIMEOUT_SECONDS = 60
PSI_DIR = "docs/_local/landing/psi"
MESSAGE_LIMIT = 300
ASK_KEY = "нужно от автора: положи ключ PSI в ~/.claude/.psi-key, chmod 600"


class Stop(Exception):
    pass


class NoKey(Exception):
    pass


def key_path() -> Path:
    return Path(os.environ.get("CLAUDE_PSI_KEY_FILE") or Path.home() / ".claude" / ".psi-key")


def load_key() -> str:
    path = key_path()
    if not path.is_file():
        raise NoKey(f"нет файла ключа PSI {path}")
    try:
        key = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise NoKey(f"файл ключа PSI {path} нечитаем")
    if not key:
        raise NoKey(f"файл ключа PSI {path} пуст")
    # http.client rejects a header value with a line break and quotes the value in its error.
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise NoKey(f"в файле ключа PSI {path} не одна строка из видимых символов ASCII")
    return key


def api_message(raw: bytes) -> str:
    """The API's own error message, or the raw body when it is not Google's JSON error."""
    text = raw.decode("utf-8", "replace")
    try:
        error = json.loads(text).get("error")
    except (ValueError, AttributeError):
        return text
    message = error.get("message") if isinstance(error, dict) else None
    return message if isinstance(message, str) else text


def request(url: str, strategy: str, key: str) -> bytes:
    # techdebt: docs/techdebt/2026-11-09-landing-audit-psi-and-browser-ga4-never-run.md
    query = urllib.parse.urlencode({"url": url, "strategy": strategy, "category": "performance"})
    req = urllib.request.Request(f"{API_URL}?{query}", headers={"X-goog-api-key": key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            status, body = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except (OSError, http.client.HTTPException):
            raw = b""
        what = "квота PSI исчерпана" if e.code == 429 else "PSI отклонил запрос"
        raise Stop(f"{what}: {e.code} {api_message(raw)}")
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        reason = getattr(e, "reason", None) or e
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise Stop(f"PSI не ответил за {TIMEOUT_SECONDS} с")
        raise Stop(f"нет ответа от PSI: {reason}")
    if status != 200:
        raise Stop(f"PSI ответил {status}")
    return body


def checked(body: bytes, key: str) -> Tuple[str, dict]:
    """(text, parsed) of the response with every occurrence of the key cut out; Stop when it is no Lighthouse result."""
    try:
        text = body.decode("utf-8").replace(key, "")
        data = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        raise Stop("ответ PSI не JSON")
    if not (isinstance(data, dict) and isinstance(data.get("lighthouseResult"), dict)):
        raise Stop("в ответе PSI нет lighthouseResult")
    return text, data


def save(path: Path, text: str):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_text(text, encoding="utf-8")
        os.replace(part, path)
    except OSError as e:
        raise Stop(f"ответ не записан: {e.strerror or e}")


def fetch(args) -> int:
    key = load_key()
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    today = args.today or datetime.date.today()
    rel = f"{PSI_DIR}/{today.isoformat()}-{args.page}-{args.lang}-{args.strategy}.json"
    try:
        text, data = checked(request(args.url, args.strategy, key), key)
        save(root / rel, text)
    except Stop as e:
        # Cut the key before shortening, so a key split by the limit cannot survive half-way.
        raise Stop(" ".join(str(e).replace(key, "").split())[:MESSAGE_LIMIT])
    experience = data.get("loadingExperience")
    field = isinstance(experience, dict) and bool(experience.get("metrics"))
    print(f"ответ: {rel}")
    print("полевые данные: есть" if field else "полевые данные: нет, только лабораторные")
    return 0


def https_url(text: str) -> str:
    if not (text.startswith("https://") and urllib.parse.urlsplit(text).netloc):
        raise argparse.ArgumentTypeError(f"не адрес https://: {text}")
    return text


def slug(text: str) -> str:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", text):
        raise argparse.ArgumentTypeError(f"не slug [a-z0-9-]: {text}")
    return text


def lang_code(text: str) -> str:
    if not re.fullmatch(r"[a-z]{2}", text):
        raise argparse.ArgumentTypeError(f"не код языка [a-z]{{2}}: {text}")
    return text


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="One PageSpeed Insights response of a page, as /landing raw material.")
    ap.add_argument("--url", required=True, type=https_url, help="address of the language version, https://")
    ap.add_argument("--page", required=True, type=slug, help="slug of the audited page")
    ap.add_argument("--lang", required=True, type=lang_code, help="language of the version, two letters")
    ap.add_argument("--strategy", required=True, choices=("mobile", "desktop"))
    ap.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    ap.add_argument("--today", type=iso_date, help="date in the file name; default: local today")
    args = ap.parse_args(argv)
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    try:
        return fetch(args)
    except NoKey as e:
        print(f"остановка: {e}\n{ASK_KEY}", file=sys.stderr)
        return 4
    except Stop as e:
        print(f"остановка: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
