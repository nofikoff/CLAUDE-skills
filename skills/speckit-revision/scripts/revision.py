#!/usr/bin/env python3
"""revision — the rows of a pre-spec revision: what a repo leaves unfinished before a new package.

The procedure around it (who decides, what gets written where) is ../SKILL.md. The script only
reads: the one write it can cause is a check command changing the tree, which it reports.

Usage:
  revision.py scan [--repo DIR] [--area GLOB...] [--today YYYY-MM-DD] [--json] [--no-checks]

Exit codes: 0 rows collected, the empty list included · 2 usage error or unreadable input ·
3 not a git repository.

--json prints one object: repo, own_repo, authors_30d, rows [{kind, ref, reason, detail}] in
REASONS order, hidden [{ref, why}], skipped [line]. Without --json the same goes out as the
author's table. A scan without check commands stays within 10 s at 30 packages and 30 debts:
at most two processes per package the journal leaves undecided (tests: SpeedTest).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, NamedTuple, Optional, Tuple

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / "docs-for-agents" / "scripts"))
import adr_affects  # the one `Affects` grammar (ADR-008), sibling skill
import techdebt_header  # the one reader of a debt header; docs-doctor reads it the same way
from techdebt_header import labels, parse_closes, problem

GATES_SH = SKILLS / "speckit-gates" / "scripts" / "gates.sh"
RETIRE_GATES_SH = SKILLS / "speckit-retire" / "scripts" / "gates.sh"
LEDGER_SH = SKILLS / "speckit-retire" / "scripts" / "ledger.sh"

EXIT_USAGE = 2
EXIT_NOT_GIT = 3

TECHDEBT = "docs/techdebt"
NOT_ENTRIES = {"README.md", "techdebt-template.md"}
LEDGER = "specs/RETIRED.md"
PACKAGE_DIR = re.compile(r"^\d{3,}-.+$")
TERMINAL = ("dissolved", "retired", "abandoned")
STALE_DAYS = 30
OWN_DAYS = 30
# Limits of check commands, in seconds; the environment overrides them in any run, and the tests rely on it.
CHECK_TIMEOUT, CHECK_TIMEOUT_ENV = 30, "REVISION_CHECK_TIMEOUT"
CHECKS_BUDGET, CHECKS_BUDGET_ENV = 300, "REVISION_CHECKS_BUDGET"
OUTPUT_WIDTH = 200
# UTF-8 takes up to four bytes a character: this much of the output holds its first line's 200 characters.
HEAD_BYTES = OUTPUT_WIDTH * 4
READ_CHUNK = 65536
# How long a killed command's leader may take to be reaped.
REAP_SECONDS = 5
# Table order: rows are grouped by reason, and an entry with several reasons is named by the first.
REASONS = ("ready-to-dissolve", "closes-when-met", "affects-overlap", "stale-us", "no-closes-when",
           "affects-stale", "dangling-pointer", "check-not-run", "waiting-decision", "after-unknown")

# A debt header is a list (`- **Label:** value`, techdebt_header.LABEL); a spec header labels lines (`**Label**: value`).
SPEC_LABEL = re.compile(r"^\*\*([^*]+?)\*\*:\s*(.*?)\s*$")
DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})\b")
POSTPONED = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:\s+—\s+(.*))?$")
# A code pointer in any comment syntax; an ERE for `git grep -E`, so no `\w`. A placeholder such as
# `<file>.md` in a template does not match.
POINTER_PREFIX = "techdebt: "
POINTER = POINTER_PREFIX + r"docs/techdebt/[A-Za-z0-9._-]+\.md"
# Unicode category Cc: an ESC sequence or an inner `\r` in a command's output or a file name would
# otherwise reach the author's terminal and the model's context as control, not as text.
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


@dataclass
class Postponed:
    until: datetime.date
    reason: str = ""


@dataclass
class Debt:
    ref: str
    next_actor: str = ""
    # Optional, not `X | None`: the system Python is 3.9 (ADR-012).
    filed: Optional[datetime.date] = None
    closes: Optional[techdebt_header.Closes] = None
    affects: list = field(default_factory=list)
    postponed: Optional[Postponed] = None
    errors: list = field(default_factory=list)


class UsageError(Exception):
    pass


class NotGit(Exception):
    pass


def repo_root(path):
    if not os.path.isdir(path):
        raise UsageError(f"--repo: нет каталога {path}")
    proc = subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise NotGit(f"не репозиторий git: {path}")
    return proc.stdout.strip()


def parse_today(value):
    if value is None:
        return datetime.date.today()
    try:
        return datetime.datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise UsageError(f"--today ждёт YYYY-MM-DD, получено '{value}'")


# ---------------------------------------------------------------- debt entries

def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def parse_postponed(lines, first_line):
    """(Postponed or None, problems) in either form: a debt's list item or a spec's header label.

    Several lines → the latest date: a postponement appended instead of replaced must not cut the
    newer one short.
    """
    values = (labels(lines, first_line).get("Postponed until", [])
              + labels(lines, first_line, SPEC_LABEL).get("Postponed until", []))
    found, problems = [], []
    for line, value in values:
        m = POSTPONED.match(value)
        until = parse_iso(m.group(1)) if m else None
        if until is None:
            problems.append(problem("Postponed until", line, f"ждёт `YYYY-MM-DD — <причина>`, получено '{value}'"))
        else:
            found.append(Postponed(until, (m.group(2) or "").strip()))
    return (max(found, key=lambda p: p.until) if found else None), problems


def parse_iso(text):
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def anchor(heading):
    """The fragment GitLab and GitHub render for a heading."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def parse_debt(file, ref, lines, first_line):
    found = labels(lines, first_line)
    debt = Debt(ref=ref)
    debt.next_actor = found.get("Next actor", [(0, "")])[0][1]
    debt.closes, problems = parse_closes(found.get("Closes when", []))
    # The grammar's own errors are the only Affects errors: there is no second validator.
    debt.affects, _, errors = adr_affects.parse_header_affects(file, lines, first_line)
    problems += [problem("Affects", e["line"], e["message"]) for e in errors]
    debt.postponed, more = parse_postponed(lines, first_line)
    problems += more
    for line, value in found.get("Filed", [])[:1]:
        m = DATE.match(value)
        debt.filed = parse_iso(m.group(1)) if m else None
        if debt.filed is None:
            problems.append(problem("Filed", line, f"ждёт YYYY-MM-DD, получено '{value}'"))
    debt.errors = sorted(problems, key=lambda p: p["line"])
    return debt


def debt_entries(root, rel):
    """The entries of one debt file, as techdebt_header.entries splits it."""
    out = []
    for entry in techdebt_header.entries(read(os.path.join(root, rel)).split("\n")):
        ref = rel
        if entry.heading is not None:
            ref = f"{rel}#{anchor(entry.heading[4:].strip())}"
        out.append(parse_debt(rel, ref, entry.lines, entry.first_line))
    return out


def debt_files(root):
    folder = os.path.join(root, TECHDEBT)
    return [f"{TECHDEBT}/{f}" for f in sorted(os.listdir(folder))
            if f.endswith(".md") and f not in NOT_ENTRIES and os.path.isfile(os.path.join(folder, f))]


# ---------------------------------------------------------------- packages

def run_script(script, args, root):
    """stdout and stderr of a sibling skill's script. Its exit code says nothing here: both gate
    scripts exit 1 on any unclosed gate, so only their `gate:` lines are read."""
    proc = subprocess.run(["bash", str(script), *args], cwd=root, capture_output=True, text=True)
    return proc.stdout, proc.stderr.strip()


def gate_state(output, name):
    # The scripts pad their fields with spaces (`say` in speckit-retire/scripts/gates.sh).
    m = re.search(rf"^gate:{re.escape(name)}\s+status:(\w+)", output, re.M)
    return m.group(1) if m else None


def first_line(text):
    return text.split("\n", 1)[0] if text else ""


def journal_key(key):
    """`NNN-slug` with the number padded as ledger.sh pads it: `0012-x` and `012-x` are one package."""
    num, slug = key.split("-", 1)
    return f"{int(num):03d}-{slug}"


class Ledger(NamedTuple):
    """The last event of every package in specs/RETIRED.md, read once per scan."""
    states: Dict[str, str]
    error: str = ""

    def state(self, key):
        return self.states.get(journal_key(key), "")


def read_ledger(root):
    """One `ledger.sh states` call: the journal grammar stays in ledger.sh, and a process per package
    made the scan grow with specs/."""
    if not os.path.isfile(os.path.join(root, LEDGER)):
        return Ledger({})
    out, err = run_script(LEDGER_SH, ["states"], root)
    states = dict(line.split("\t", 1) for line in out.split("\n") if "\t" in line)
    return Ledger(states, err if err and not states else "")


def probe_package(root, key, ledger, today):
    """(row, hidden, skipped lines) of one package, probing from the cheapest signal up."""
    ref = f"specs/{key}"
    if ledger.error:
        return None, None, [f"{ref}: журнал не прочитан — {first_line(ledger.error)}"]
    if ledger.state(key) in TERMINAL:
        return None, None, []
    skipped = []
    spec_file = os.path.join(root, ref, "spec.md")
    if os.path.isfile(spec_file):
        postponed, problems = parse_postponed(header_lines(read(spec_file)), 1)
        skipped = field_notes(f"{ref}/spec.md", problems)
        if postponed and postponed.until > today:
            return None, hidden_entry(ref, postponed), skipped
    out, err = run_script(GATES_SH, ["status", "--package", ref], root)
    implement = gate_state(out, "implement")
    if implement is None:
        unread = f"{ref}: gate:implement не прочитан — {first_line(err) or 'нет строки в выводе'}"
        return None, None, skipped + [unread]
    if implement == "OK":
        return row("package", ref, "ready-to-dissolve", "gate:implement status:OK"), None, skipped
    if implement != "UNKNOWN":
        return None, None, skipped
    # Only an undecided implement gate falls back to in-branch: where code lands straight on the
    # integration branch, in-branch passes with the first commit of a step, mid-run. The other gates
    # of the script (greps over code trees and neighbour repos) answer nothing asked here.
    out, err = run_script(RETIRE_GATES_SH, ["dissolve", key, "--only", "in-branch"], root)
    in_branch = gate_state(out, "in-branch")
    if in_branch == "PASS":
        detail = "gate:implement status:UNKNOWN · gate:in-branch status:PASS"
        return row("package", ref, "ready-to-dissolve", detail), None, skipped
    return None, None, skipped


def field_notes(where, problems):
    """`skipped` lines for header fields no row carries: a broken `Filed` or `Postponed until` is
    otherwise read as absent, and the author who fixes nothing sees the same row again.

    `Closes when` and `Affects` errors are in the detail of their rows already.
    """
    return [f"{where}: строка {p['line']}: {p['field']} {p['message']}"
            for p in problems if p["field"] not in ("Closes when", "Affects")]


def package_keys(root):
    folder = os.path.join(root, "specs")
    return [d for d in sorted(os.listdir(folder))
            if PACKAGE_DIR.match(d) and os.path.isdir(os.path.join(folder, d))]


def scan_packages(root, today, ledger, result):
    if not os.path.isdir(os.path.join(root, "specs")):
        result["skipped"].append("нет specs/ — пакетов нет")
        return
    if not os.path.isfile(os.path.join(root, LEDGER)):
        result["skipped"].append(f"нет {LEDGER} — журнал пуст, каждый пакет считается живым")
    keys = package_keys(root)
    with ThreadPoolExecutor(max_workers=8) as pool:
        probes = list(pool.map(lambda k: probe_package(root, k, ledger, today), keys))
    for found, hidden, skipped in probes:
        if found:
            result["rows"].append(found)
        if hidden:
            result["hidden"].append(hidden)
        result["skipped"] += skipped


def header_lines(text):
    lines = text.split("\n")
    end = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
    return lines[:end]


# ---------------------------------------------------------------- debt rows

def row(kind, ref, reason, detail):
    return {"kind": kind, "ref": ref, "reason": reason, "detail": detail}


def hidden_entry(ref, postponed):
    why = f"postponed until {postponed.until.isoformat()}"
    return {"ref": ref, "why": f"{why} — {postponed.reason}" if postponed.reason else why}


def debt_row(debt, reasons):
    """One row per entry: the first reason in REASONS order names it, the others join the detail.

    Two rows for one entry would ask for two decisions on it, and a decision per reason group
    (SKILL.md) could then close and postpone the same entry at once. A fact without a reason
    (a check that ran and was not met) goes last.
    """
    reasons.sort(key=lambda r: REASONS.index(r[0]) if r[0] else len(REASONS))
    return row("debt", debt.ref, reasons[0][0], " · ".join(detail for _, detail in reasons))


class Hidden(Exception):
    """The entry waits on a live package: it leaves the table until that package's journal event."""


class Conditions:
    """Evaluates `Closes when`. Check commands run one at a time: a tree fingerprint taken around a
    command would credit it with a change a parallel one made."""

    def __init__(self, root, today, own, ledger, run_checks=True):
        self.root, self.today, self.own = root, today, own
        self.ledger, self.run_checks = ledger, run_checks
        self.timeout = env_seconds(CHECK_TIMEOUT_ENV, CHECK_TIMEOUT)
        self.deadline = time.monotonic() + env_seconds(CHECKS_BUDGET_ENV, CHECKS_BUDGET)
        self.fingerprint = None

    def reasons(self, debt):
        """[(reason or None, detail)]; a None reason is a fact for the detail of a row built anyway."""
        closes = debt.closes
        if closes is None:
            broken = [e for e in debt.errors if e["field"] == "Closes when"]
            if broken:
                return [("no-closes-when", f"Closes when не разобран (строка {broken[0]['line']}): {broken[0]['message']}")]
            return [("no-closes-when", "без условия закрытия")]
        if closes.kind == "after":
            return self.after(closes.value)
        if closes.kind == "decision":
            age = f", {(self.today - debt.filed).days} дн." if debt.filed else ""
            return [("waiting-decision", f"ждём: {closes.value}{age}")]
        if not self.own:
            return [("check-not-run", closes.command)]
        if not self.run_checks:
            return [("check-not-run", f"проверка пропущена на повторном проходе (--no-checks): `{closes.command}`")]
        return self.check(closes.command)

    def after(self, value):
        state = self.ledger.state(value[len("specs/"):])
        if state in ("dissolved", "retired"):
            return [("closes-when-met", f"{value}: {state}")]
        if state == "abandoned":
            return [("closes-when-met", f"{value}: abandoned — пакет отменён")]
        if state == "reopened" or os.path.isdir(os.path.join(self.root, value)):
            raise Hidden(f"ждёт {value}")
        return [("after-unknown", f"{value} нет ни в дереве, ни в журнале — условие не наступит")]

    def check(self, command):
        left = self.deadline - time.monotonic()
        if left <= 0:
            return [("check-not-run", f"время ревизии исчерпано: `{command}`")]
        limit = min(self.timeout, left)
        before = self.fingerprint if self.fingerprint is not None else tree_fingerprint(self.root)
        code, line = run_check(self.root, command, limit)
        # The tree after this command is the tree before the next one: nothing else runs in between.
        self.fingerprint = tree_fingerprint(self.root)
        changes = tree_changes(before, self.fingerprint)
        if changes:
            # Not rolled back: the change may be the author's own work, made in parallel.
            state = "timeout" if code is None else f"exit {code}"
            return [("check-not-run", f"команда изменила дерево ({state}): {', '.join(changes)}")]
        if code is None:
            why = "время ревизии исчерпано" if limit < self.timeout else f"timeout {fmt_seconds(limit)} с"
            return [("check-not-run", f"{why}: `{command}`")]
        if code == 0:
            return [("closes-when-met", f"exit 0 · {line}" if line else "exit 0")]
        return [(None, f"условие не наступило: exit {code}" + (f" · {line}" if line else ""))]


def tree_changes(before, after):
    """What a command changed, in the words of a row: HEAD first, then the changed paths."""
    out = []
    if before.head != after.head:
        out.append(f"HEAD сдвинулся ({fmt_head(before.head)} → {fmt_head(after.head)})")
    out += sorted(p for p in set(before.files) | set(after.files) if before.files.get(p) != after.files.get(p))
    return out


def fmt_head(head):
    commit, ref = head
    return f"{ref.removeprefix('refs/heads/') if ref else 'detached'}@{commit[:7] or 'unborn'}"


def env_seconds(name, default):
    """A limit the tests lower through the environment; anything unreadable keeps the default."""
    try:
        value = float(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


def fmt_seconds(value):
    return f"{value:g}"


class Fingerprint(NamedTuple):
    """The tree a check runs against. `head` is (commit, symbolic ref), each "" where git reports none."""
    head: Tuple[str, str]
    files: Dict[str, str]  # path → content hash


def head_state(root):
    """Where HEAD stands, as (commit, symbolic ref).

    A command that moves HEAD on a clean tree (checkout, reset --hard, merge, commit) rewrites files
    that differ from HEAD neither before nor after, so the file listing alone cannot see it.
    """
    def line(*args):
        proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        return proc.stdout.strip() if proc.returncode == 0 else ""

    return line("rev-parse", "--verify", "-q", "HEAD"), line("symbolic-ref", "-q", "HEAD")


def tree_fingerprint(root):
    """HEAD plus the path → content hash of every changed and untracked-not-ignored file.

    Hashes, not names: a second edit of an already modified file changes no list of names.
    """
    head = head_state(root)
    paths = sorted(set(adr_affects.git_listing(root, "diff", "HEAD", "--name-only", "-z", check=False))
                   | set(adr_affects.git_listing(root, "ls-files", "--others", "--exclude-standard", "-z", check=False)))
    marks = {}
    for p in paths:
        full = os.path.join(root, p)
        if os.path.isfile(full):
            marks[p] = content_hash(full)
        else:
            marks[p] = "<not a file>" if os.path.lexists(full) else "<deleted>"
    return Fingerprint(head, marks)


def content_hash(path):
    """Hashed here, not by `git hash-object --stdin-paths`: git reads a name starting with `"` as
    C-quoted, fails the whole batch, and one such name then hid every other file's change."""
    digest = hashlib.sha1()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(READ_CHUNK), b""):
                digest.update(chunk)
    except OSError as e:
        # This file alone: one that vanished or turned unreadable since the listing is still compared.
        return f"<unreadable {e.errno}>"
    return digest.hexdigest()


def read_head(fd, deadline):
    """(first HEAD_BYTES of the stream, whether it reached EOF before the deadline); the rest is read and dropped."""
    head = b""
    while True:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            return head, False
        chunk = os.read(fd, READ_CHUNK)
        if not chunk:
            return head, True
        if len(head) < HEAD_BYTES:
            head = (head + chunk)[:HEAD_BYTES]


def kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        # Nothing left to kill: macOS answers EPERM when the group holds only the leader's zombie.
        pass
    try:
        proc.wait(timeout=REAP_SECONDS)
    except subprocess.TimeoutExpired:
        pass


def run_check(root, command, timeout):
    """(exit code or None on timeout, first output line cut to 200 characters).

    The output streams through a bounded head, so a check printing gigabytes costs no memory. EOF is
    waited for under the same deadline: a child that outlives the command in its own session keeps
    the pipe open, and the kill cannot reach it, so the wait ends by the clock and never by the child.
    """
    proc = subprocess.Popen(["bash", "-c", command], cwd=root, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.monotonic() + timeout
    try:
        head, eof = read_head(proc.stdout.fileno(), deadline)
        if eof:
            try:
                proc.wait(timeout=max(deadline - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                eof = False
        if not eof:
            kill_group(proc)
            return None, ""
    finally:
        proc.stdout.close()
    return proc.returncode, printable(first_line(head.decode("utf-8", errors="replace")).rstrip("\r"))[:OUTPUT_WIDTH]


def printable(text):
    return CONTROL.sub(" ", text)


def own_repo(root, today):
    """(own, authors over 30 days): at most two addresses, ours among them.

    Merges and bots count. A clone nobody here touched for a month is foreign even with one
    author, so its debt commands are never run.
    """
    since = (today - datetime.timedelta(days=OWN_DAYS)).isoformat()
    log = subprocess.run(["git", "log", f"--since={since}", "--format=%aE"], cwd=root, capture_output=True, text=True)
    authors = {a.strip().lower() for a in log.stdout.split("\n") if a.strip()} if log.returncode == 0 else set()
    me = subprocess.run(["git", "config", "user.email"], cwd=root, capture_output=True, text=True).stdout.strip().lower()
    return bool(me) and 0 < len(authors) <= 2 and me in authors, len(authors)


def age_reasons(debt, today):
    if debt.next_actor.strip().lower() != "us" or debt.filed is None:
        return []
    age = (today - debt.filed).days
    return [("stale-us", f"Next actor: us, {age} дн. с {debt.filed.isoformat()}")] if age > STALE_DAYS else []


class AffectsIndex:
    """The tree and the feature's area, for the two rows that compare `Affects` with paths."""

    def __init__(self, root, area):
        tracked = adr_affects.PathIndex(adr_affects.tracked_files(root))
        self.tracked = tracked
        self.area = bool(area)
        files, self.area_dirs = set(), set()
        for glob in area:
            if adr_affects.WILDCARD.search(glob):
                files |= set(tracked.matching(glob))
                # An area not in the tree yet still nests with a debt glob by its fixed part.
                prefix = adr_affects.literal_prefix(glob)
                if prefix:
                    self.area_dirs.add(prefix + "/")
            elif glob.endswith("/") or os.path.isdir(os.path.join(root, glob)):
                self.area_dirs.add(glob.rstrip("/") + "/")
            else:
                files.add(glob)
        self.area_files = adr_affects.PathIndex(files)

    def overlaps(self, glob):
        return bool(self.area_files.matching(glob)) or any(adr_affects.glob_matches(glob, d) for d in self.area_dirs)

    def reasons(self, debt):
        out = []
        broken = [e for e in debt.errors if e["field"] == "Affects"]
        if broken:
            out.append(("affects-stale", f"Affects не разобран (строка {broken[0]['line']}): {broken[0]['message']}"))
        elif debt.affects and not any(self.tracked.matching(g) for g in debt.affects):
            out.append(("affects-stale", "ни один glob Affects не совпал с файлом: " + " · ".join(debt.affects)))
        hit = [g for g in debt.affects if self.area and self.overlaps(g)]
        if hit:
            out.append(("affects-overlap", "Affects в области фичи: " + " · ".join(hit)))
        return out


def affects_index(root, area, result):
    """None when `Affects` cannot be compared; the reason goes to `skipped` once."""
    try:
        adr_affects.require_full_match()
    except adr_affects.OldPython:
        result["skipped"].append("сравнение Affects пропущено: Python < 3.13")
        return None
    if not area:
        result["skipped"].append("область фичи не задана (--area): строк affects-overlap нет")
    return AffectsIndex(root, area)


def scan_debts(root, area, today, conditions, result):
    if not os.path.isdir(os.path.join(root, TECHDEBT)):
        result["skipped"].append(f"нет {TECHDEBT}/ — долгов нет")
        return
    debts = [d for rel in debt_files(root) for d in debt_entries(root, rel)]
    index = affects_index(root, area, result)
    for debt in debts:
        result["skipped"] += field_notes(debt.ref, debt.errors)
        if debt.postponed and debt.postponed.until > today:
            result["hidden"].append(hidden_entry(debt.ref, debt.postponed))
            continue
        try:
            reasons = conditions.reasons(debt)
        except Hidden as waits:
            result["hidden"].append({"ref": debt.ref, "why": str(waits)})
            continue
        reasons += age_reasons(debt, today)
        if index is not None:
            reasons += index.reasons(debt)
        if any(reason for reason, _ in reasons):
            result["rows"].append(debt_row(debt, reasons))


def scan_pointers(root, result):
    """`dangling-pointer` rows: a pointer in a tracked file outside docs/ and specs/ naming an entry that is gone.

    A pointer takes no postponement — one edit fixes it."""
    proc = subprocess.run(["git", "grep", "-n", "-o", "-I", "-z", "-E", POINTER, "--", ".",
                           ":(exclude)docs/", ":(exclude)specs/"], cwd=root, capture_output=True)
    if proc.returncode not in (0, 1):
        result["skipped"].append(f"указатели в коде не искались: {first_line(proc.stderr.decode(errors='replace'))}")
        return
    for record in proc.stdout.decode("utf-8", errors="surrogateescape").split("\n"):
        parts = record.split("\0")
        if len(parts) != 3:
            continue
        path, line, pointer = parts
        target = pointer[len(POINTER_PREFIX):]
        if not os.path.isfile(os.path.join(root, target)):
            result["rows"].append(row("pointer", f"{path}:{line}", "dangling-pointer", f"нет {target}"))


def scan(root, area, today, run_checks=True):
    result = {"repo": root, "own_repo": None, "authors_30d": None, "rows": [], "hidden": [], "skipped": []}
    result["own_repo"], result["authors_30d"] = own_repo(root, today)
    ledger = read_ledger(root)
    scan_packages(root, today, ledger, result)
    scan_debts(root, area, today, Conditions(root, today, result["own_repo"], ledger, run_checks), result)
    scan_pointers(root, result)
    result["rows"].sort(key=lambda r: (REASONS.index(r["reason"]), r["ref"]))
    result["hidden"].sort(key=lambda h: h["ref"])
    return result


# ---------------------------------------------------------------- output

REASON_LABELS = {
    "ready-to-dissolve": "работа закончена",
    "closes-when-met": "условие наступило",
    "affects-overlap": "в области фичи",
    "stale-us": "наш, > 30 дней",
    "no-closes-when": "без условия",
    "affects-stale": "пути устарели",
    "dangling-pointer": "висящий указатель",
    "check-not-run": "не проверено",
    "waiting-decision": "ждёт решения",
    "after-unknown": "пакет неизвестен",
}
WIDTH = 100
# When "Что" and "Факт" do not both fit, the fact keeps at least this much of the row.
FACT_WIDTH = 24


def clip(text, width):
    if len(text) <= width:
        return text
    # A cut must not leave half of a `\|` escape behind.
    return text[:max(width - 1, 0)].rstrip("\\") + "…"


def cell(text):
    return printable(text).replace("|", "\\|")


def render_markdown(result):
    lines = []
    if result["own_repo"] is not None:
        side = "свой" if result["own_repo"] else "чужой"
        lines += [f"Репо {result['repo']}: {side}, авторов за 30 дней: {result['authors_30d']}", ""]
    if not result["rows"]:
        lines.append("Недоделанного нет.")
    else:
        lines += ["| # | Что | Почему | Факт |", "|---|---|---|---|"]
        notes = []
        for n, r in enumerate(result["rows"], 1):
            what_full = cell(r["ref"][len(TECHDEBT) + 1:] if r["ref"].startswith(TECHDEBT + "/") else r["ref"])
            fact_full = cell(r["detail"])
            label = REASON_LABELS[r["reason"]]
            room = WIDTH - len(f"| {n} |  | {label} |  |")
            what = what_full
            if len(what_full) + len(fact_full) > room:
                what = clip(what_full, room - min(len(fact_full), max(room - len(what_full), FACT_WIDTH)))
            fact = clip(fact_full, room - len(what))
            lines.append(f"| {n} | {what} | {label} | {fact} |")
            if what != what_full or fact != fact_full:
                notes.append(printable(f"{n}. {r['ref']} — {r['detail']}"))
        # Rows stay within the terminal; what a cell had to cut is given in full under the table.
        if notes:
            lines += [""] + notes
    if result["hidden"]:
        lines += ["", f"Скрыто до даты ({len(result['hidden'])}):"] + [f"- {h['ref']}: {h['why']}" for h in result["hidden"]]
    if result["skipped"]:
        lines += ["", "Не проверялось:"] + [f"- {s}" for s in result["skipped"]]
    return "\n".join(lines)


def cmd_scan(a):
    root = repo_root(a.repo)
    result = scan(root, a.area, parse_today(a.today), run_checks=not a.no_checks)
    print(json.dumps(result, ensure_ascii=False, indent=1) if a.json else render_markdown(result))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="revision.py")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("scan")
    s.add_argument("--repo", default=".")
    s.add_argument("--area", nargs="+", action="extend", default=[], metavar="GLOB")
    s.add_argument("--today")
    s.add_argument("--json", action="store_true")
    s.add_argument("--no-checks", action="store_true")
    try:
        a = p.parse_args(argv)
        if a.cmd is None:
            p.error("нужна подкоманда: scan")
    except SystemExit as e:
        return EXIT_USAGE if e.code else 0
    try:
        return cmd_scan(a)
    except UsageError as e:
        print(str(e), file=sys.stderr)
        return EXIT_USAGE
    except NotGit as e:
        print(str(e), file=sys.stderr)
        return EXIT_NOT_GIT
    except OSError as e:
        # Raised in a probe thread too: pool.map re-raises it here with its own type.
        where = f"{os.fsdecode(e.filename)}: {e.strerror}" if e.filename else str(e)
        print(f"нечитаемый вход — {where}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
