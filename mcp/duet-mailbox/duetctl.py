#!/usr/bin/env python3
"""Install and operate the Duet mailbox: `python3 duetctl.py install|uninstall|rotate-token|status|tunnel-off`.

Python 3.9, stdlib only (ADR-012): the author runs it with the system interpreter. The token never reaches the
output by default: the output of a command a Claude Code session runs lands in its transcript (FR-016).
Tests replace launchctl and pbcopy through DUETCTL_LAUNCHCTL and DUETCTL_PBCOPY.
"""
import argparse
import dataclasses
import json
import os
import plistlib
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from duet_mailbox import PROTOCOL_VERSION, config  # noqa: E402

MAILBOX_LABEL = "local.claude.duet-mailbox"
TUNNEL_LABEL = "local.claude.duet-tunnel"
# A session started from an IDE has a cut-down PATH; these are where Homebrew and uv put their binaries.
FALLBACK_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin")
BOOTSTRAP_ATTEMPTS = 4
BOOTSTRAP_PAUSE = 0.5
SOCKET_TIMEOUT = 1.0
HTTP_TIMEOUT = 5.0
WAF_TIMEOUT = 10.0
DEFAULT_TUNNEL_NAME = "duet-mailbox"
# Only /duet reaches the mailbox; every other path and host gets 404 from cloudflared itself (FR-015).
INGRESS_PATH = "^/duet(/.*)?$"


class CtlError(Exception):
    """A failure the author acts on; the message never carries the token."""


def say(line: str) -> None:
    print(line, flush=True)


# --- launchd ------------------------------------------------------------------------------------------------


def launchctl_path() -> str:
    return os.environ.get("DUETCTL_LAUNCHCTL", "/bin/launchctl")


def domain() -> str:
    return "gui/{}".format(os.getuid())


def agents_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def plist_path(label: str) -> Path:
    return agents_dir() / (label + ".plist")


def launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([launchctl_path()] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=30)


def bootout(label: str) -> None:
    launchctl("bootout", "{}/{}".format(domain(), label))  # an agent that is not loaded is not an error


def bootstrap(label: str) -> None:
    # launchd finishes a bootout asynchronously: a bootstrap right after it can fail with EIO and pass a moment
    # later.
    for attempt in range(BOOTSTRAP_ATTEMPTS):
        proc = launchctl("bootstrap", domain(), str(plist_path(label)))
        if proc.returncode == 0:
            return
        if attempt + 1 < BOOTSTRAP_ATTEMPTS:
            time.sleep(BOOTSTRAP_PAUSE)
    detail = (proc.stderr or proc.stdout).decode("utf-8", "replace").strip()
    raise CtlError("launchctl bootstrap {} не прошёл (код {}): {}".format(label, proc.returncode, detail))


def write_atomic(path: Path, data: bytes, mode: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))  # created 0600
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(temp, mode)
        os.replace(temp, str(path))
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise
    return path


def write_plist(label: str, data: dict) -> Path:
    # launchd refuses a plist that group or others can write.
    return write_atomic(plist_path(label), plistlib.dumps(data), 0o644)


def mailbox_plist(settings: config.Config, layout: config.Paths) -> dict:
    return {
        "Label": MAILBOX_LABEL,
        "ProgramArguments": [settings.uv, "run", "--script", str(HERE / "server.py")],
        "WorkingDirectory": str(HERE),
        "EnvironmentVariables": {"DUET_MAILBOX_HOME": str(layout.home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
        "RunAtLoad": True,
        "KeepAlive": True,
        # Background would let macOS throttle the process the hooks expect an answer from within 300 ms.
        "ProcessType": "Interactive",
        "StandardOutPath": str(layout.logs / "mailbox.stdout.log"),
        "StandardErrorPath": str(layout.logs / "mailbox.stderr.log"),
    }


def tunnel_plist(settings: config.Config, layout: config.Paths) -> dict:
    return {
        "Label": TUNNEL_LABEL,
        "ProgramArguments": [settings.cloudflared, "tunnel", "--config", str(layout.tunnel_config), "run"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(layout.logs / "tunnel.stdout.log"),
        "StandardErrorPath": str(layout.logs / "tunnel.stderr.log"),
    }


# --- tunnel -------------------------------------------------------------------------------------------------


def tunnel_id(credentials: Path) -> str:
    """TunnelID from the credentials file `cloudflared tunnel create` wrote; nothing else of it is read or shown."""
    try:
        data = json.loads(credentials.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CtlError("файла credentials нет: {}".format(credentials)) from None
    except (OSError, ValueError) as exc:
        raise CtlError("файл credentials {} не читается: {}".format(credentials, exc.__class__.__name__)) from None
    value = data.get("TunnelID") if isinstance(data, dict) else None
    if not isinstance(value, str) or not value:
        raise CtlError("в {} нет TunnelID: это не файл из cloudflared tunnel create".format(credentials))
    return value


def tunnel_yaml(tunnel: str, credentials: str, host: str, port: int) -> str:
    # The UUID, not the name: resolving a name needs cert.pem, which the setup deletes (tasks.md T023).
    # JSON strings are valid YAML scalars, so no value needs escaping rules of its own.
    quote = json.dumps
    return "\n".join([
        "# Written by duetctl.py install; the next install overwrites it.",
        "tunnel: {}".format(quote(tunnel)),
        "credentials-file: {}".format(quote(credentials)),
        "ingress:",
        "  - hostname: {}".format(quote(host)),
        "    path: {}".format(quote(INGRESS_PATH)),
        "    service: {}".format(quote("http://127.0.0.1:{}".format(port))),
        "  - service: {}".format(quote("http_status:404")),
        "",
    ])


def public_url(settings: config.Config) -> str:
    return "https://{}/duet".format(settings.host)


def waf_check(url: str) -> Tuple[bool, str]:
    """From the Mac, the public host must answer 403 from Cloudflare itself (FR-028).

    Through the proxy every answer carries Cloudflare's headers, so the code decides: 401 with a Bearer
    challenge is the mailbox, i.e. the request passed where the WAF rule should have stopped it.
    """
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=WAF_TIMEOUT) as response:
            code, headers = response.status, response.headers
    except urllib.error.HTTPError as exc:
        code, headers = exc.code, exc.headers
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or exc
        name = reason.__class__.__name__ if isinstance(reason, BaseException) else str(reason)
        return False, "WAF: НЕ проверен (нет ответа: {})".format(name)
    from_cloudflare = (headers.get("Server") or "").lower() == "cloudflare" and bool(headers.get("CF-RAY"))
    if code == 403 and from_cloudflare:
        return True, "WAF: на месте (403)"
    if code == 401 and "bearer" in (headers.get("WWW-Authenticate") or "").lower():
        return False, "WAF: НЕТ (ответил почтовый ящик, 401)"
    return False, "WAF: НЕТ ({}{})".format(code, "" if from_cloudflare else ", без заголовков Cloudflare")


# --- config -------------------------------------------------------------------------------------------------


def find_tool(name: str) -> Optional[str]:
    dirs = os.environ.get("PATH", "").split(os.pathsep) + [os.path.expanduser(d) for d in FALLBACK_DIRS]
    found = shutil.which(name, path=os.pathsep.join(d for d in dirs if d))
    return os.path.abspath(found) if found else None


def current_settings(layout: config.Paths) -> Optional[config.Config]:
    """config.json as it is, None before the first install; a file that cannot be used stops the command."""
    if not layout.config.exists():
        return None
    try:
        return config.load(layout.config)
    except config.ConfigError as exc:
        raise CtlError(str(exc)) from None


def new_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits (FR-016)


# --- commands -----------------------------------------------------------------------------------------------


def install(args: argparse.Namespace) -> int:
    """Everything is checked before the first write: a refused install leaves no half-made state."""
    base = current_settings(config.paths()) or config.Config()
    uv = find_tool("uv")
    if uv is None:
        raise CtlError("uv не найден ни в PATH, ни в {}: без него launchd не запустит server.py".format(
            ", ".join(FALLBACK_DIRS)))
    settings = dataclasses.replace(
        base, token=base.token or new_token(), host=args.host or base.host, uv=uv, gitleaks=find_tool("gitleaks"),
        cloudflared=find_tool("cloudflared"))
    tunnel = None
    if not args.no_tunnel:
        credentials = args.credentials or settings.credentials_file
        if not settings.host:
            raise CtlError("для tunnel нужен --host (публичный хост почтового ящика); только локально — --no-tunnel")
        if not credentials:
            raise CtlError("для tunnel нужен --credentials <файл, который написал cloudflared tunnel create>")
        if settings.cloudflared is None:
            raise CtlError("cloudflared не найден ни в PATH, ни в {}".format(", ".join(FALLBACK_DIRS)))
        credentials = os.path.abspath(os.path.expanduser(credentials))
        tunnel = tunnel_id(Path(credentials))
        settings = dataclasses.replace(settings, credentials_file=credentials,
                                       tunnel_name=args.tunnel or settings.tunnel_name or DEFAULT_TUNNEL_NAME)
    layout = config.ensure_state_dir()
    config.save(settings, layout.config)
    say("каталог состояния: {}".format(layout.home))
    say("токен: {}".format("прежний" if base.token else
                           "создан; значение не выводится, rotate-token кладёт новый в буфер обмена"))
    for name in ("uv", "gitleaks", "cloudflared"):
        say("{}: {}".format(name, getattr(settings, name) or "НЕ найден"))
    if settings.gitleaks is None:
        say("без gitleaks почтовый ящик не записывает тексты событий (FR-010)")
    write_plist(MAILBOX_LABEL, mailbox_plist(settings, layout))
    bootout(MAILBOX_LABEL)
    bootstrap(MAILBOX_LABEL)
    say("launchd agent {} загружен".format(MAILBOX_LABEL))
    if tunnel is not None:
        text = tunnel_yaml(tunnel, settings.credentials_file, settings.host, settings.port)
        write_atomic(layout.tunnel_config, text.encode("utf-8"), config.FILE_MODE)
        write_plist(TUNNEL_LABEL, tunnel_plist(settings, layout))
        bootout(TUNNEL_LABEL)
        bootstrap(TUNNEL_LABEL)
        say("tunnel {}: {} → 127.0.0.1:{}, остальное — 404".format(settings.tunnel_name, public_url(settings),
                                                                   settings.port))
        say("launchd agent {} загружен".format(TUNNEL_LABEL))
    return 0


def tunnel_off(args: argparse.Namespace) -> int:
    """Close the public entrance in one command; the mailbox and its journal keep running (FR-016)."""
    bootout(TUNNEL_LABEL)
    path = plist_path(TUNNEL_LABEL)
    if path.exists():
        path.unlink()  # a plist left in LaunchAgents would bring the tunnel back at the next login
        say("{}: снят, plist удалён; журнал пишется дальше; вернуть — duetctl.py install".format(TUNNEL_LABEL))
    else:
        say("{}: не установлен".format(TUNNEL_LABEL))
    return 0


def uninstall(args: argparse.Namespace) -> int:
    for label in (MAILBOX_LABEL, TUNNEL_LABEL):
        bootout(label)
        path = plist_path(label)
        if path.exists():
            path.unlink()
            say("{}: снят, plist удалён".format(label))
    layout = config.paths()
    if args.purge and layout.home.exists():
        shutil.rmtree(str(layout.home))
        say("каталог состояния удалён: {}".format(layout.home))
    elif layout.home.exists():
        say("каталог состояния оставлен: {} (удаляет --purge)".format(layout.home))
    return 0


def rotate_token(args: argparse.Namespace) -> int:
    layout = config.paths()
    settings = current_settings(layout)
    if settings is None:
        raise CtlError("почтовый ящик не установлен: сначала duetctl.py install")
    token = new_token()
    if not args.print:
        # Clipboard first: if it fails, the old token stays valid instead of an unknown new one replacing it.
        pbcopy = os.environ.get("DUETCTL_PBCOPY", "/usr/bin/pbcopy")
        try:
            subprocess.run([pbcopy], input=token.encode("utf-8"), check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            raise CtlError("буфер обмена недоступен ({}): токен не сменён".format(pbcopy)) from None
    config.save(dataclasses.replace(settings, token=token), layout.config)
    if args.print:
        say(token)
    else:
        say("токен в буфере обмена; прежний больше не действует")
    return 0


def check_mode(path: Path, expected: int, label: str) -> bool:
    try:
        actual = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        say("{}: НЕТ ({})".format(label, path))
        return False
    ok = actual & ~expected == 0
    say("{}: права {:04o}{}".format(label, actual, "" if ok else " — шире {:04o}".format(expected)))
    return ok


def probe_socket(path: Path) -> Tuple[bool, str]:
    """Any JSON answer means a mailbox listens: `ping` is no op, so it answers unknown_op and writes nothing."""
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.settimeout(SOCKET_TIMEOUT)
    try:
        conn.connect(str(path))
        conn.sendall(json.dumps({"op": "ping", "v": PROTOCOL_VERSION}).encode("utf-8") + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(4096)
            if not chunk:
                break
            data += chunk
        answer = json.loads(data.decode("utf-8", "replace"))
        return isinstance(answer, dict), "отвечает"
    except (OSError, ValueError) as exc:
        return False, exc.__class__.__name__
    finally:
        conn.close()


def call_tool(settings: config.Config, name: str, arguments: Optional[dict] = None) -> dict:
    """One JSON-RPC tools/call over streamable HTTP (stateless, JSON answers: research.md R5)."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments or {}}}
    request = urllib.request.Request(
        "http://127.0.0.1:{}/duet".format(settings.port), data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                 "Authorization": "Bearer {}".format(settings.token)})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            answer = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise CtlError("HTTP {}".format(exc.code)) from None
    except (OSError, ValueError) as exc:
        raise CtlError(exc.__class__.__name__) from None
    if "error" in answer:
        raise CtlError("JSON-RPC: {}".format(answer["error"].get("message")))
    result = answer.get("result") or {}
    texts = [item.get("text", "") for item in result.get("content", []) if isinstance(item, dict)]
    if result.get("isError"):
        raise CtlError("; ".join(texts) or "ошибка инструмента")
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    try:
        return json.loads(texts[0])
    except (IndexError, ValueError):
        raise CtlError("ответ инструмента не JSON") from None


def status(args: argparse.Namespace) -> int:
    layout = config.paths()
    ok = check_mode(layout.home, config.DIR_MODE, "каталог состояния {}".format(layout.home))
    ok = check_mode(layout.config, config.FILE_MODE, "config.json") and ok
    alive, detail = probe_socket(layout.sock)
    say("сокет: {}".format("отвечает" if alive else "НЕ отвечает ({})".format(detail)))
    ok = ok and alive
    try:
        settings = current_settings(layout)
    except CtlError as exc:
        say("инструмент status: не вызван, config.json не читается: {}".format(exc))
        return 1
    if settings is None or not settings.token:
        say("инструмент status: не вызван, почтовый ящик не установлен")
        return 1
    try:
        report = call_tool(settings, "status")
    except CtlError as exc:
        say("инструмент status: НЕ отвечает ({})".format(exc))
        ok = False
    else:
        say("инструмент status:")
        for key, value in report.items():
            say("  {}: {}".format(key, json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list))
                                  else value))
    if settings.host:
        waf_ok, line = waf_check(public_url(settings))
        say(line)
        ok = ok and waf_ok
    else:
        say("WAF: не проверяется — tunnel не настроен (в config.json нет host)")
    return 0 if ok else 1


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="duetctl.py", description=__doc__.splitlines()[0])
    commands = root.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("install", help="state dir, token, launchd agents")
    cmd.add_argument("--no-tunnel", action="store_true", help="only the local mailbox, no Cloudflare tunnel")
    cmd.add_argument("--host", help="public host of the tunnel")
    cmd.add_argument("--tunnel", help="name of the named tunnel, for the record (default duet-mailbox)")
    cmd.add_argument("--credentials", help="credentials file written by `cloudflared tunnel create`")
    cmd.set_defaults(run=install)
    cmd = commands.add_parser("tunnel-off", help="stop the public entrance; the journal keeps running")
    cmd.set_defaults(run=tunnel_off)
    cmd = commands.add_parser("uninstall", help="remove the launchd agents")
    cmd.add_argument("--purge", action="store_true", help="remove the state dir too")
    cmd.set_defaults(run=uninstall)
    cmd = commands.add_parser("rotate-token", help="new token; the old one stops at once")
    cmd.add_argument("--print", action="store_true", help="print the token instead of copying it")
    cmd.set_defaults(run=rotate_token)
    cmd = commands.add_parser("status", help="local checks and the status tool")
    cmd.set_defaults(run=status)
    return root


def main(argv: Optional[List[str]] = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except CtlError as exc:
        print("duetctl: {}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
