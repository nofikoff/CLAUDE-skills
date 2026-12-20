"""Secret redaction before anything reaches the journal (FR-010, research.md R6).

Two sources: gitleaks rules on the text, and the exact values of the local secrets files that githooks/leakscan.py
checks commits against. Any failure raises RedactionError, and the caller records NOT_RECORDED instead of the
text: an unredacted text never reaches the journal.
"""
from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import os
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

NOT_RECORDED = "[не записано: ошибка фильтра секретов]"
LOCAL_RULE = "local-secret"
DEFAULT_TIMEOUT = 5.0
# A change of the secrets files re-reads the values at once (`_watched`); the period is the backstop for a change
# their names, mtimes and sizes do not show, and is long because every re-read parses every file.
REFRESH_SECONDS = 3600.0
# gitleaks processes at once: a backlog (the spool after a stop, a scrub pass) must not make each of them miss
# DEFAULT_TIMEOUT, and a timeout records NOT_RECORDED for good.
MAX_PROCESSES = 8
# Any code gitleaks does not use for its own failures (1, and 2 for a Go panic): found leaks stay distinct.
LEAKS_FOUND = 42

_REPO = Path(__file__).resolve().parents[3]
_LEAKSCAN = _REPO / "githooks" / "leakscan.py"
_leakscan: ModuleType | None = None


class RedactionError(Exception):
    """Redaction did not complete; the message carries no part of the text."""


def marker(rule: str) -> str:
    return f"[секрет вырезан: {rule}]"


def _leakscan_module() -> ModuleType:
    global _leakscan
    if _leakscan is None:
        spec = importlib.util.spec_from_file_location("duet_mailbox._leakscan", _LEAKSCAN)
        if spec is None or spec.loader is None:
            raise RedactionError(f"cannot load {_LEAKSCAN}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[spec.name]
            raise
        _leakscan = module
    return _leakscan


def _line_bounds(text: str, first: int, last: int) -> tuple[int, int]:
    """Offsets of lines `first`..`last` (1-based, inclusive), newlines around them excluded."""
    starts = [0]
    starts.extend(index + 1 for index, char in enumerate(text) if char == "\n")
    if not 1 <= first <= last <= len(starts):
        raise RedactionError(f"gitleaks reported lines {first}-{last} of a {len(starts)}-line text")
    end = starts[last] - 1 if last < len(starts) else len(text)
    return starts[first - 1], end


def _cut(text: str, spans: list[tuple[int, int, str]]) -> str:
    """Replace every span; overlapping spans merge under the first one's rule, so no fragment survives."""
    merged: list[list] = []
    for start, end, rule in sorted(spans, key=lambda span: (span[0], -span[1])):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, rule])
    parts: list[str] = []
    cursor = 0
    for start, end, rule in merged:
        parts.append(text[cursor:start])
        parts.append(marker(rule))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def _occurrences(text: str, value: str, rule: str) -> list[tuple[int, int, str]]:
    spans = []
    start = text.find(value)
    while start != -1:
        spans.append((start, start + len(value), rule))
        start = text.find(value, start + 1)
    return spans


class Redactor:
    def __init__(self, gitleaks: str | None, *, config: Path, secrets_top: Path | None,
                 timeout: float = DEFAULT_TIMEOUT, refresh: float = REFRESH_SECONDS,
                 clock: Callable[[], float] = time.monotonic, processes: int = MAX_PROCESSES):
        """`gitleaks` is the absolute path from config.json; None (not installed) fails every call."""
        self.gitleaks = gitleaks
        self.config = Path(config)
        self.secrets_top = secrets_top
        self.timeout = timeout
        self.refresh = refresh
        self._clock = clock
        self._local: list[str] = []
        self._loaded_at: float | None = None
        self._watched_at_load: tuple | None = None
        self._processes = asyncio.Semaphore(processes)

    def _secret_files(self) -> list[Path]:
        """The files `leakscan.load_secrets(None, secrets_top)` reads, chosen the way it chooses them."""
        listed = os.environ.get("LEAKSCAN_SECRETS")
        if listed:
            return [Path(item) for item in listed.split(":") if item]
        return _leakscan_module().default_secret_files(self.secrets_top) if self.secrets_top is not None else []

    def _watched(self) -> tuple:
        """Name, mtime and size of each secrets file: a few stat calls, against a read of every file."""
        watched = []
        for path in self._secret_files():
            info = os.stat(path)
            watched.append((str(path), info.st_mtime_ns, info.st_size))
        return tuple(watched)

    def _local_values(self) -> list[str]:
        now = self._clock()
        try:
            watched = self._watched()
            if (self._loaded_at is None or watched != self._watched_at_load
                    or now - self._loaded_at >= self.refresh):
                pairs = _leakscan_module().load_secrets(None, self.secrets_top)
                self._local = [value for value, _alias in pairs]
                self._loaded_at = now
                # Taken before the read: a file that changes meanwhile is read again by the next call.
                self._watched_at_load = watched
        except RedactionError:
            raise
        except Exception as exc:  # leakscan's own errors name a file, never a value
            raise RedactionError(f"local secrets: {exc.__class__.__name__}: {exc}") from None
        return self._local

    async def _run(self, args: list[str], text: str) -> tuple[int, bytes, bytes]:
        """(exit code, stdout, stderr) of gitleaks over `text`; at most `processes` run at a time."""
        async with self._processes:
            try:
                # cwd "/": gitleaks reads .gitleaksignore from its working directory. Own session: a timeout kills
                # the whole group, since wait() returns only once every holder of the pipes has exited.
                proc = await asyncio.create_subprocess_exec(
                    *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, cwd="/", start_new_session=True)
            except OSError as exc:
                raise RedactionError(f"cannot start gitleaks: {exc.__class__.__name__}") from None
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(text.encode("utf-8", "replace")),
                                                        self.timeout)
            except asyncio.TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                await proc.wait()
                raise RedactionError(f"gitleaks did not answer within {self.timeout:g} s") from None
            return proc.returncode, stdout, stderr

    async def _findings(self, text: str) -> list[dict]:
        if not self.gitleaks:
            raise RedactionError("gitleaks is not configured")
        args = [self.gitleaks, "stdin", "--no-banner", "--no-color", "--log-level", "error",
                "--report-format", "json", "--report-path", "-", "--config", str(self.config),
                "--exit-code", str(LEAKS_FOUND),
                # The text is the author's prompt or Claude's answer: a comment in it must not switch a rule off.
                "--ignore-gitleaks-allow"]
        returncode, stdout, stderr = await self._run(args, text)
        if returncode not in (0, LEAKS_FOUND):
            tail = stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            raise RedactionError(f"gitleaks exit {returncode}: {tail[0][:200]}")
        try:
            findings = json.loads(stdout)
        except ValueError:
            raise RedactionError("gitleaks report is not JSON") from None
        if not isinstance(findings, list) or not all(isinstance(item, dict) for item in findings):
            raise RedactionError("gitleaks report is not a list of findings")
        if returncode == LEAKS_FOUND and not findings:
            raise RedactionError("gitleaks reported leaks and listed none")
        return findings

    async def redact(self, text: str) -> str:
        if not text:
            return text
        local = self._local_values()
        spans: list[tuple[int, int, str]] = []
        for finding in await self._findings(text):
            rule = str(finding.get("RuleID") or "unknown")
            secret = finding.get("Secret") or finding.get("Match") or ""
            found = _occurrences(text, secret, rule) if isinstance(secret, str) and secret else []
            if not found:
                # A secret gitleaks found after decoding (base64, hex, percent) is not in the text as reported;
                # its lines are the one location gitleaks gives reliably, so they go whole.
                try:
                    first, last = int(finding["StartLine"]), int(finding["EndLine"])
                except (KeyError, TypeError, ValueError):
                    raise RedactionError(f"a {rule} finding has no location") from None
                start, end = _line_bounds(text, first, last)
                found = [(start, end, rule)]
            spans.extend(found)
        for value in local:
            spans.extend(_occurrences(text, value, LOCAL_RULE))
        return _cut(text, spans) if spans else text
