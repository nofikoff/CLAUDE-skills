#!/usr/bin/env python3
"""gsc_fetch — the `gsc` source of /seo: Search Console queries of one property, one snapshot.

Snapshot layout and stop rules: ../references/contract.md §Layout, §Source contract, §Sources. Endpoints checked
against developers.google.com on 2026-10-11 (ADR-044).

Usage: gsc_fetch.py auth --client-file PATH [--timeout SECONDS]
       gsc_fetch.py sites
       gsc_fetch.py fetch --site SITE_URL [--days N] [--root DIR] [--today YYYY-MM-DD]
Exit codes: 0 done · 2 usage error · 3 stopped, nothing written · 4 no authorization.
The authorization file: $CLAUDE_GSC_OAUTH_FILE, else ~/.claude/.gsc-oauth.json — never under a project's docs/.
"""
import argparse
import base64
import datetime
import hashlib
import http.server
import json
import os
import secrets
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import gsc_file
from seo_status import find_root, iso_date

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://www.googleapis.com/webmasters/v3"
ROW_LIMIT = 25000
DAYS = 90
LAG_DAYS = 3
TIMEOUT_SECONDS = 30.0
AUTH_WAIT_SECONDS = 300.0
QUOTA_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "dailyLimitExceeded"}
REAUTH = "запусти gsc_fetch.py auth --client-file <json OAuth-клиента>"


class Stop(Exception):
    def __init__(self, what: str, ask: str):
        super().__init__(what)
        self.what, self.ask = what, ask


class NoAuth(Exception):
    pass


class Usage(Exception):
    pass


def url(name: str, default: str) -> str:
    # Overridable so the tests can point the client at a local server; nothing else sets these.
    return os.environ.get(name) or default


def cred_path() -> Path:
    return Path(os.environ.get("CLAUDE_GSC_OAUTH_FILE") or Path.home() / ".claude" / ".gsc-oauth.json")


def load_creds() -> Dict[str, str]:
    path = cred_path()
    if not path.is_file():
        raise NoAuth()
    try:
        creds = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Stop(f"файл авторизации {path} нечитаем", REAUTH)
    if not all(isinstance(creds.get(k), str) and creds[k] for k in ("client_id", "refresh_token")):
        raise Stop(f"в файле авторизации {path} нет client_id или refresh_token", REAUTH)
    return creds


def call(method: str, address: str, form: Optional[Dict[str, str]] = None, body: Optional[dict] = None,
         token: Optional[str] = None) -> Tuple[int, dict]:
    headers = {"Accept": "application/json"}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(address, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            return resp.status, _json(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, _json(e.read())
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise Stop(f"нет ответа: {getattr(e, 'reason', None) or e}", "проверить сеть и повторить")


def _json(raw: bytes) -> dict:
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def access_token(creds: Dict[str, str]) -> str:
    form = {"client_id": creds["client_id"], "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"}
    if creds.get("client_secret"):
        form["client_secret"] = creds["client_secret"]
    status, data = call("POST", url("SEO_GSC_TOKEN_URL", TOKEN_URL), form=form)
    if status == 200 and data.get("access_token"):
        return data["access_token"]
    if data.get("error") == "invalid_grant":
        raise Stop("токен Search Console истёк или отозван", REAUTH)
    raise Stop(f"токен Search Console не обновлён: {status} {data.get('error') or ''}".rstrip(), REAUTH)


def api(method: str, path: str, token: str, site: str, body: Optional[dict] = None) -> dict:
    status, data = call(method, url("SEO_GSC_API_URL", API_URL) + path, body=body, token=token)
    if status == 200:
        return data
    err = data.get("error") if isinstance(data.get("error"), dict) else {}
    reasons = {e.get("reason") for e in err.get("errors") or [] if isinstance(e, dict)}
    if status == 429 or reasons & QUOTA_REASONS or err.get("status") == "RESOURCE_EXHAUSTED":
        raise Stop("квота Search Console исчерпана", "повторить позже")
    if status == 401:
        raise Stop("токен Search Console отклонён", REAUTH)
    if status == 403:
        raise Stop(f"нет доступа к ресурсу {site}",
                   "добавить аккаунт авторизации пользователем ресурса в Search Console")
    if status == 404:
        raise Stop(f"ресурса {site} нет у аккаунта", "выбрать ресурс из gsc_fetch.py sites")
    if status >= 500:
        raise Stop(f"нет ответа: {status} от Search Console", "повторить")
    raise Stop(f"Search Console отклонила запрос: {status} {err.get('message') or ''}".rstrip(), "проверить --site")


def sites(args) -> int:
    token = access_token(load_creds())
    entries = api("GET", "/sites", token, "—").get("siteEntry") or []
    for e in sorted(entries, key=lambda e: e.get("siteUrl", "")):
        print(f"{e.get('siteUrl', '')}  {e.get('permissionLevel', '')}")
    return 0


def fetch(args) -> int:
    root, _, _ = find_root(args.root.resolve() if args.root else None)
    today = args.today or datetime.date.today()
    end = today - datetime.timedelta(days=LAG_DAYS)
    start = end - datetime.timedelta(days=args.days - 1)
    token = access_token(load_creds())
    path = f"/sites/{urllib.parse.quote(args.site, safe='')}/searchAnalytics/query"
    stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    rows: List[Dict[str, str]] = []
    start_row = 0
    while True:
        body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": ["query", "page"],
                "rowLimit": ROW_LIMIT, "startRow": start_row}
        page = api("POST", path, token, args.site, body).get("rows") or []
        for r in page:
            keys = list(r.get("keys") or []) + ["", ""]
            rows.append({
                "source": gsc_file.SOURCE, "fetched_at": stamp, "geo": "", "lang": "",
                "query": keys[0], "page": keys[1],
                "clicks": str(int(round(r.get("clicks") or 0))), "impressions": str(int(round(r.get("impressions") or 0))),
                "position": f"{float(r.get('position') or 1):.2f}",
                "start_date": start.isoformat(), "end_date": end.isoformat(),
            })
        if len(page) < ROW_LIMIT:
            break
        start_row += ROW_LIMIT
    rel = gsc_file.write(root, today, args.site, rows)
    print(f"снимок: {rel}\nстрок: {len(rows)}\nпериод: {start.isoformat()} — {end.isoformat()}")
    return 0


class _Redirect(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
        if "code" in q or "error" in q:
            self.server.answer = q
        body = "Авторизация получена — окно можно закрыть.".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def write_creds(path: Path, creds: Dict[str, str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(creds, f, ensure_ascii=False, indent=2)
        f.write("\n")


def auth(args) -> int:
    target = cred_path()
    root, _, _ = find_root(None)
    docs = (root / "docs").resolve()
    resolved = target.expanduser().resolve()
    if resolved == docs or docs in resolved.parents:
        raise Usage(f"файл авторизации не пишется под docs/ проекта: {target}")
    try:
        client = json.loads(Path(args.client_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Usage(f"нечитаем --client-file: {args.client_file}")
    installed = client.get("installed") if isinstance(client, dict) else None
    if not (isinstance(installed, dict) and installed.get("client_id")):
        raise Usage("--client-file не OAuth-клиент типа Desktop: нет installed.client_id")
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(24)
    server = http.server.HTTPServer(("127.0.0.1", 0), _Redirect)
    server.timeout = 1
    server.answer = None
    redirect = f"http://127.0.0.1:{server.server_address[1]}"
    consent = url("SEO_GSC_AUTH_URL", AUTH_URL) + "?" + urllib.parse.urlencode({
        "client_id": installed["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "code_challenge": challenge, "code_challenge_method": "S256",
        "state": state,
    })
    print(f"открой в браузере: {consent}", flush=True)
    deadline = time.monotonic() + args.timeout
    try:
        while server.answer is None and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    answer = server.answer
    if answer is None:
        raise Stop("согласие не получено за отведённое время", "повторить auth и подтвердить доступ в браузере")
    if answer.get("error"):
        raise Stop(f"отказ на экране согласия: {answer['error']}", "повторить auth и подтвердить доступ")
    if answer.get("state") != state:
        raise Stop("ответ согласия не от этого запуска: state не совпадает", "повторить auth")
    form = {"client_id": installed["client_id"], "code": answer.get("code", ""), "code_verifier": verifier,
            "grant_type": "authorization_code", "redirect_uri": redirect}
    if installed.get("client_secret"):
        form["client_secret"] = installed["client_secret"]
    status, data = call("POST", url("SEO_GSC_TOKEN_URL", TOKEN_URL), form=form)
    if status != 200 or not data.get("refresh_token"):
        raise Stop(f"Google не выдал refresh token: {status} {data.get('error') or ''}".rstrip(), "повторить auth")
    write_creds(target, {
        "client_id": installed["client_id"], "client_secret": installed.get("client_secret", ""),
        "refresh_token": data["refresh_token"], "scope": data.get("scope", SCOPE),
        "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    print(f"авторизация сохранена: {target}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Search Console queries of one property, as a /seo snapshot.")
    sub = ap.add_subparsers(dest="command", required=True)
    a = sub.add_parser("auth", help="authorize read-only Search Console access and save the refresh token")
    a.add_argument("--client-file", required=True, help="OAuth client JSON of type Desktop from Google Cloud")
    a.add_argument("--timeout", type=float, default=AUTH_WAIT_SECONDS)
    sub.add_parser("sites", help="properties the authorized account can read")
    f = sub.add_parser("fetch", help="write the snapshot of one property")
    f.add_argument("--site", required=True, help="siteUrl as Search Console names it: sc-domain:host or https://host/")
    f.add_argument("--days", type=int, default=DAYS)
    f.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    f.add_argument("--today", type=iso_date, help="date in the snapshot name; default: local today")
    args = ap.parse_args(argv)
    if args.command == "fetch":
        if args.days < 1:
            ap.error("--days должен быть ≥ 1")
        if args.root is not None and not args.root.is_dir():
            ap.error(f"--root не каталог: {args.root}")
    try:
        return {"auth": auth, "sites": sites, "fetch": fetch}[args.command](args)
    except Usage as e:
        print(str(e), file=sys.stderr)
        return 2
    except NoAuth:
        print("остановка: нет авторизации Search Console\n"
              "нужно от автора: запусти gsc_fetch.py auth --client-file … или пропусти источник", file=sys.stderr)
        return 4
    except Stop as e:
        print(f"остановка: {e.what}\nнужно от автора: {e.ask}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
