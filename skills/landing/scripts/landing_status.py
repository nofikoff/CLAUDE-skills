#!/usr/bin/env python3
"""landing_status — the `status` mode of /landing: what conversion work a project holds, read-only.

Layout, block list and audit-file grammar: ../references/contract.md. The output format is pinned by
../tests/test_landing_status.py.

Usage: landing_status.py [--root DIR] [--today YYYY-MM-DD] [--next | --handoffs]
Exit codes: 0 output printed, violations included · 2 usage error.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

AUDIT_MAX_AGE_DAYS = 90
GIT_TIMEOUT = 10
HEADER_SCAN_LINES = 10


class Block(NamedTuple):
    slug: str
    zone: str
    text: bool


# Audit-pass order; the contract's §Blocks pins this list (tests/test_landing_status.py).
LANDING_BLOCKS = ("measurement", "functional-bugs", "speed", "mobile-layout", "message-match", "first-screen",
                  "value-proposition", "primary-cta", "booking-path", "contact-channels", "forms", "social-proof",
                  "trust-signals", "why-us", "pricing", "objections-faq", "section-order", "distractions",
                  "copy-readability")
TEXT_BLOCKS = ("message-match", "first-screen", "value-proposition", "primary-cta", "trust-signals", "why-us", "pricing",
               "objections-faq", "copy-readability")
SEO_BLOCKS = ("seo-title", "seo-meta-description", "seo-url", "seo-h1", "seo-heading-outline", "seo-internal-links",
              "seo-structured-data")
BLOCKS = (tuple(Block(s, "/landing", s in TEXT_BLOCKS) for s in LANDING_BLOCKS)
          + tuple(Block(s, "/seo", False) for s in SEO_BLOCKS))
BLOCK_BY_SLUG = {b.slug: b for b in BLOCKS}
BLOCK_ORDER = {b.slug: i for i, b in enumerate(BLOCKS)}

# Expected `owner` per block, `<page>` standing for the audit's slug; the contract's §Boundary pins this table.
OWNER = {b.slug: "/landing" if b.zone == "/landing" else "/seo page <page>" for b in BLOCKS}
OWNER["seo-internal-links"] = "/seo audit internal-links"

SOURCES = ("page-browser", "ga4", "psi", "manual")
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}
ACTION_TYPES = ("fix", "test", "instrument", "investigate")
DRAFT_ACTIONS = ("fix", "test")
REQUIRED_COLUMNS = ("block", "problem", "basis", "severity", "action_type", "owner", "action")

DATE = r"\d{4}-\d{2}-\d{2}"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
MD_NAME = re.compile(rf"({SLUG})\.md")
SHA = re.compile(r"[0-9a-fA-F]{40}")
HEADER_LINES = (("Date", re.compile(r"\*\*Date:\*\*\s*(.*)")), ("Commit", re.compile(r"\*\*Commit:\*\*\s*(.*)")),
                ("Files", re.compile(r"\*\*Files:\*\*\s*(.*)")))
FINDINGS_HEADING = re.compile(r"##\s+findings\b.*", re.IGNORECASE)
HEADING = re.compile(r"##\s+.+")
SEPARATOR_CELL = re.compile(r":?-{3,}:?")
CELL_SPLIT = re.compile(r"(?<!\\)\|")

# A file under each raw-material directory: a rule ignoring only some extensions would pass a directory probe.
LOCAL_PROBES = ("docs/_local/landing/shots/probe.png", "docs/_local/landing/ga4/probe.csv",
                "docs/_local/landing/psi/probe.json")
NO_LANDING = "docs/landing/ нет — результатов работы над конверсией в проекте нет."
CHAIN_DONE = "цепочка пройдена; следующая страница — по решению автора"

NEIGHBOUR = "seo"
NEIGHBOUR_TIMEOUT = 5


class Finding(NamedTuple):
    page: str
    line: int
    block: str
    problem: str
    severity: str
    action_type: str
    owner: str


class Audit:
    def __init__(self, page: str, date: datetime.date):
        self.page = page
        self.date = date
        self.findings: List[Finding] = []
        self.stale: List[str] = []
        self.unchecked: Optional[str] = None


class Report:
    def __init__(self, root: Path, today: datetime.date, in_git: bool):
        self.root = root
        self.today = today
        self.in_git = in_git
        self.notes: List[str] = []
        self.warnings: List[str] = []
        self.violations: List[Tuple[str, int, str]] = []

    def violation(self, rel: str, reason: str, line: Optional[int] = None, field: Optional[str] = None):
        # techdebt: docs/techdebt/2026-10-12-landing-status-prints-raw-project-text.md
        head = rel + (f":{line}" if line else "") + (f" {field}" if field else "")
        self.violations.append((rel, line or 0, f"{head} — {reason}"))


class Scan:
    """What the audits and drafts directories hold: entry paths, the audits that survived, valid (page, block) drafts."""

    def __init__(self):
        self.files: List[str] = []
        self.audits: List[Audit] = []
        self.drafts: Set[Tuple[str, str]] = set()


class Groups:
    def __init__(self):
        self.handoffs: List[Finding] = []
        self.to_draft: List[Finding] = []
        self.drafted: List[Finding] = []
        self.non_text: List[Finding] = []


def parse_date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


# git(), find_root(), read_text(), entries() and Neighbour are copied from /seo's status script, never imported (ADR-017).
def git(cwd: Path, *args: str, literal_paths: bool = True) -> Optional[subprocess.CompletedProcess]:
    # Optional locks off: even a read-only git call may otherwise refresh the project's index.
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    if literal_paths:
        # `--` does not stop git reading a Files path as magic (`:/x` counts from the repository toplevel) or as a glob.
        env["GIT_LITERAL_PATHSPECS"] = "1"
    try:
        return subprocess.run(["git", "-C", str(cwd), *args], env=env, capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None


def find_root(explicit: Optional[Path]) -> Tuple[Path, bool, Optional[str]]:
    """(root, in_git, note) — git toplevel of the cwd, the cwd outside git, or --root as given."""
    if explicit is not None:
        r = git(explicit, "rev-parse", "--show-toplevel")
        return explicit, bool(r and r.returncode == 0), None
    cwd = Path.cwd().resolve()
    r = git(cwd, "rev-parse", "--show-toplevel")
    if r and r.returncode == 0 and r.stdout.strip():
        return Path(r.stdout.strip()), True, None
    return cwd, False, "вне git — корень: текущий каталог"


def read_text(path: Path, rel: str, report: Report) -> Optional[str]:
    try:
        return path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        report.violation(rel, "нечитаем: не UTF-8")
    except OSError as e:
        report.violation(rel, f"нечитаем: {e.strerror or e}")
    return None


def entries(directory: Path) -> List[Path]:
    """Files of a contract directory; dotfiles are OS litter (.DS_Store), not contract entries."""
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if not p.name.startswith("."))


def rel_of(report: Report, path: Path) -> str:
    return path.relative_to(report.root).as_posix()


def ignored(root: Path, path: str) -> bool:
    # check-ignore refuses literal pathspecs; path_problem refuses `:` magic before it gets here.
    r = git(root, "check-ignore", "-q", "--no-index", "--", path, literal_paths=False)
    return bool(r and r.returncode == 0)


def check_local_ignored(report: Report):
    if not all(ignored(report.root, probe) for probe in LOCAL_PROBES):
        report.warnings.append("предупреждение: docs/_local/ не исключён из git — снимки страниц попадут в историю")


class Neighbour:
    """The sibling skill's status script, taken from the skills directory this script is installed in, never from PATH."""

    def __init__(self, name: str, root: Path, today: datetime.date):
        self.name = name
        self.script = Path(__file__).resolve().parents[2] / name / "scripts" / f"{name}_status.py"
        self.args = ["--root", str(root), "--today", today.isoformat()]
        self.failure: Optional[str] = None

    def fail(self, reason: str) -> Optional[str]:
        self.failure = reason
        return None

    def run(self, flag: str) -> Optional[str]:
        """stdout of the neighbour called with `flag`; None after a failure, whose reason stays in `failure`."""
        if not self.script.is_file():
            return self.fail("не установлен")
        try:
            r = subprocess.run([sys.executable, str(self.script), flag, *self.args], capture_output=True, text=True,
                               timeout=NEIGHBOUR_TIMEOUT)
        except subprocess.TimeoutExpired:
            return self.fail(f"не ответил за {NEIGHBOUR_TIMEOUT} с")
        except UnicodeDecodeError:
            return self.fail("ответ не по формату")
        except OSError:
            return self.fail("не установлен")
        if r.returncode != 0:
            return self.fail(f"завершился с кодом {r.returncode}")
        return r.stdout

    def next_line(self) -> str:
        """The last line of the full status: the neighbour's `--next` line as it came, or the note why there is none."""
        out = self.run("--next")
        if out is not None:
            line = out[:-1] if out.endswith("\n") else out
            if line.strip() and "\n" not in line:
                return f"Соседний скилл: {line}"
            self.fail("ответ не по формату")
        return f"Соседний скилл: /{self.name} недоступен — {self.failure}"


def split_cells(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [_clean(c) for c in CELL_SPLIT.split(s)]


def _clean(cell: str) -> str:
    c = cell.replace("\\|", "|").strip()
    if len(c) >= 2 and c.startswith("`") and c.endswith("`"):
        c = c[1:-1].strip()
    return c


def basis_problem(basis: str, today: datetime.date) -> Optional[str]:
    if basis == "эвристика":
        return None
    m = re.fullmatch(r"измерено (\S+) (\S+)", basis)
    if not m:
        return "не эвристика и не измерено <source> YYYY-MM-DD"
    source, stamp = m.groups()
    if source not in SOURCES:
        return "источник не из " + ", ".join(SOURCES)
    date = parse_date(stamp) if re.fullmatch(DATE, stamp) else None
    if date is None:
        return "дата не разбирается"
    return "дата позже сегодняшней" if date > today else None


def check_row(report: Report, rel: str, page: str, line: int, cell: Dict[str, str]) -> Optional[Finding]:
    problems: List[Tuple[str, str]] = []
    block = BLOCK_BY_SLUG.get(cell["block"])
    if block is None:
        problems.append(("block", "не из списка блоков"))
    if not cell["problem"]:
        problems.append(("problem", "пусто"))
    reason = basis_problem(cell["basis"], report.today)
    if reason:
        problems.append(("basis", reason))
    if cell["severity"] not in SEVERITY_RANK:
        problems.append(("severity", "не high, medium или low"))
    if cell["action_type"] not in ACTION_TYPES:
        problems.append(("action_type", "не fix, test, instrument или investigate"))
    if block is not None:
        expected = OWNER[block.slug].replace("<page>", page)
        if cell["owner"] != expected:
            problems.append(("owner", f"ожидается {expected}"))
    if not cell["action"]:
        problems.append(("action", "пусто"))
    for field, why in problems:
        report.violation(rel, why, line, field)
    if problems:
        return None
    return Finding(page, line, cell["block"], cell["problem"], cell["severity"], cell["action_type"], cell["owner"])


def findings_header_lines(lines: List[str]) -> List[int]:
    """Lines of every table header that carries every required column."""
    required = set(REQUIRED_COLUMNS)
    return [n for n, l in enumerate(lines, 1)
            if l.lstrip().startswith("|") and required <= {c.lower() for c in split_cells(l)}]


def read_findings(report: Report, rel: str, page: str, text: str) -> List[Finding]:
    # techdebt: docs/techdebt/2026-10-12-landing-findings-split-on-unicode-line-breaks.md
    lines = text.splitlines()
    headings = [n for n, l in enumerate(lines, 1) if FINDINGS_HEADING.fullmatch(l.rstrip())]
    for n in headings[1:]:
        report.violation(rel, "повтор раздела ## Findings, читается первый", n)
    start = headings[0] if headings else None
    end = len(lines) + 1
    block: List[Tuple[int, str]] = []
    if start is not None:
        end = next((n for n in range(start + 1, len(lines) + 1) if HEADING.fullmatch(lines[n - 1].rstrip())), end)
        for n in range(start + 1, end):
            line = lines[n - 1]
            if line.lstrip().startswith("|"):
                block.append((n, line))
            elif block:
                break
    # Every findings table but the one read is named: otherwise its findings would drop out of the counts,
    # the chain and the handoffs silently.
    read_header_at = block[0][0] if block else None
    for n in findings_header_lines(lines):
        if n == read_header_at:
            continue
        inside = start is not None and start < n < end
        report.violation(rel, "вторая таблица находок в разделе, читается первая" if inside
                         else "таблица находок вне раздела ## Findings", n)
    if not block:
        return []
    if len(block) < 2 or not all(SEPARATOR_CELL.fullmatch(c) for c in split_cells(block[1][1])):
        report.violation(rel, "нет таблицы", start, "## Findings")
        return []
    columns = [c.lower() for c in split_cells(block[0][1])]
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    for c in missing:
        report.violation(rel, "нет колонки", block[0][0], c)
    if missing:
        return []
    found = []
    for n, line in block[2:]:
        cells = split_cells(line)
        if len(cells) != len(columns):
            report.violation(rel, "не та длина строки", n)
            continue
        finding = check_row(report, rel, page, n, dict(zip(columns, cells)))
        if finding:
            found.append(finding)
    return found


def read_header(report: Report, rel: str, text: str) -> Dict[str, Tuple[int, str]]:
    """Label -> (line, value) of the first header line of each kind in the scan window; a repeat is a violation."""
    found: Dict[str, Tuple[int, str]] = {}
    # techdebt: docs/techdebt/2026-10-12-landing-findings-split-on-unicode-line-breaks.md
    for n, line in enumerate(text.splitlines()[:HEADER_SCAN_LINES], 1):
        for label, pattern in HEADER_LINES:
            m = pattern.fullmatch(line.strip())
            if not m:
                continue
            if label in found:
                report.violation(rel, "повтор строки, читается первая", n, label)
            else:
                found[label] = (n, m.group(1).strip())
    return found


def path_problem(report: Report, path: str) -> Optional[str]:
    root = report.root
    # A leading `:` is git pathspec magic, which check-ignore still honours: `:/x` there counts from the repository toplevel.
    if os.path.isabs(path) or ".." in Path(path).parts or path.startswith(":"):
        return "путь за корнем проекта"
    try:
        (root / path).resolve().relative_to(root.resolve())
    except ValueError:
        return "путь за корнем проекта"
    if report.in_git and ignored(root, path):
        return "путь под .gitignore"
    # techdebt: docs/techdebt/2026-10-12-landing-files-path-case-and-symlink.md
    if (root / path).exists():
        return None
    if report.in_git:
        r = git(root, "log", "--format=%H", "-1", "--", path)
        if r and r.returncode == 0 and r.stdout.strip():
            return None
    return "нет ни в дереве, ни в истории"


ANCESTOR, REWRITTEN, ABSENT = "ancestor", "rewritten", "absent"


def commit_relation(root: Path, sha: str) -> Optional[str]:
    """How `sha` relates to HEAD: an ancestor, a commit left behind by a rewritten branch, or absent; None when git did not answer."""
    r = git(root, "merge-base", "--is-ancestor", sha, "HEAD")
    if r is None:
        return None
    return {0: ANCESTOR, 1: REWRITTEN}.get(r.returncode, ABSENT)


def changed_after(root: Path, sha: str, files: List[str], relation: str) -> Optional[bool]:
    """Whether the files changed after `sha`; None when git did not answer."""
    if relation == REWRITTEN:
        # A squash or rebase merge puts the audited content on HEAD under another commit, so `sha..HEAD` would hold
        # the merge itself; comparing content tells a merged branch from a later edit.
        r = git(root, "diff", "--quiet", sha, "HEAD", "--", *files)
        return None if r is None or r.returncode not in (0, 1) else r.returncode == 1
    r = git(root, "log", "--format=%H", "-1", f"{sha}..HEAD", "--", *files)
    if r is None or r.returncode != 0:
        return None
    return bool(r.stdout.strip())


def read_audit(report: Report, rel: str, page: str, path: Path) -> Optional[Audit]:
    """The audit, or None when a file-level violation excludes it."""
    text = read_text(path, rel, report)
    if text is None:
        return None
    head = read_header(report, rel, text)
    excluded = False
    date = None
    if "Date" not in head:
        report.violation(rel, "нет строки `**Date:** YYYY-MM-DD`")
        excluded = True
    else:
        n, value = head["Date"]
        date = parse_date(value) if re.fullmatch(DATE, value) else None
        if date is None:
            report.violation(rel, f"не дата YYYY-MM-DD: {value}", n, "Date")
            excluded = True
        elif date > report.today:
            report.violation(rel, "позже сегодняшней даты", n, "Date")
            excluded = True
    files: List[str] = []
    if "Files" not in head:
        report.violation(rel, "нет строки `**Files:**`")
        excluded = True
    else:
        files = re.findall(r"`([^`]+)`", head["Files"][1])
        if not files:
            report.violation(rel, "нет путей в обратных кавычках", head["Files"][0], "Files")
            excluded = True
    sha = None
    if report.in_git:
        if "Commit" not in head:
            report.violation(rel, "нет строки `**Commit:** <sha>`")
            excluded = True
        elif not SHA.fullmatch(head["Commit"][1]):
            report.violation(rel, f"не 40 hex: {head['Commit'][1]}", head["Commit"][0], "Commit")
            excluded = True
        else:
            sha = head["Commit"][1]
    if excluded or date is None:
        return None

    audit = Audit(page, date)
    relation = None
    if sha is not None:
        relation = commit_relation(report.root, sha)
        if relation is None:
            audit.unchecked = "git не ответил"
        elif relation == ABSENT:
            report.violation(rel, "нет в истории проекта", head["Commit"][0], "Commit")
            audit.unchecked = "sha не в истории"
    invalid = False
    for f in files:
        problem = path_problem(report, f)
        if problem:
            report.violation(rel, f"{problem}: {f}", head["Files"][0], "Files")
            invalid = True
    if invalid and audit.unchecked is None:
        audit.unchecked = "недопустимый путь в Files"
    if (report.today - date).days > AUDIT_MAX_AGE_DAYS:
        audit.stale.append("по дате")
    if sha is not None and relation is not None and audit.unchecked is None:
        changed = changed_after(report.root, sha, files, relation)
        if changed is None:
            audit.unchecked = "git не ответил"
        elif changed:
            audit.stale.append("по коммиту")
    audit.findings = read_findings(report, rel, page, text)
    return audit


def split_draft(name: str) -> Optional[Tuple[str, str]]:
    """(page, block): the block is the longest text block the name ends with, not whatever follows the first dash."""
    for block in sorted(TEXT_BLOCKS, key=len, reverse=True):
        if name.endswith("-" + block):
            return name[:-len(block) - 1], block
    return None


def scan_project(report: Report) -> Scan:
    # techdebt: docs/techdebt/2026-10-12-landing-handoffs-runs-full-git-checks.md
    scan = Scan()
    for p in entries(report.root / "docs/landing/audits"):
        rel = rel_of(report, p)
        scan.files.append(rel)
        m = MD_NAME.fullmatch(p.name)
        if not (m and p.is_file()):
            report.violation(rel, "имя не по шаблону <slug>.md")
            continue
        audit = read_audit(report, rel, m.group(1), p)
        if audit is not None:
            scan.audits.append(audit)
    for p in entries(report.root / "docs/landing/drafts"):
        m = MD_NAME.fullmatch(p.name)
        draft = split_draft(m.group(1)) if m and p.is_file() else None
        if draft is None:
            report.violation(rel_of(report, p), "имя не по шаблону <page>-<block>.md")
        else:
            scan.drafts.add(draft)
    return scan


def group_findings(scan: Scan) -> Groups:
    groups = Groups()
    for audit in scan.audits:
        for f in audit.findings:
            block = BLOCK_BY_SLUG[f.block]
            if f.owner.startswith("/seo"):
                groups.handoffs.append(f)
            elif block.text and f.action_type in DRAFT_ACTIONS:
                # techdebt: docs/techdebt/2026-10-12-landing-draft-staleness-vs-audit.md
                (groups.drafted if (f.page, f.block) in scan.drafts else groups.to_draft).append(f)
            else:
                groups.non_text.append(f)
    return groups


def next_step(scan: Scan, groups: Groups) -> Tuple[bool, str]:
    """(is a command, text): the first step of the chain that applies, in the order ChainTest pins."""
    if not scan.files:
        return True, "/landing audit <page>"
    if not scan.audits:
        return False, f"исправить нарушения в {scan.files[0]}"
    stale = [a for a in scan.audits if a.stale]
    if stale:
        oldest = min(stale, key=lambda a: (a.date, a.page))
        return True, f"/landing audit {oldest.page}"
    if groups.to_draft:
        f = min(groups.to_draft, key=lambda f: (SEVERITY_RANK[f.severity], BLOCK_ORDER[f.block], f.page, f.line))
        return True, f"/landing draft {f.page} {f.block}"
    return False, CHAIN_DONE


def handoff_lines(groups: Groups) -> List[str]:
    """The `--handoffs` output, one line per finding; format and order: the contract's §Handoffs."""
    return [json.dumps({"page": f.page, "block": f.block, "problem": f.problem, "severity": f.severity, "command": f.owner},
                       ensure_ascii=False)
            for f in sorted(groups.handoffs, key=lambda f: (f.page, f.line))]


def audit_line(report: Report, audit: Audit) -> str:
    parts = []
    if audit.stale:
        parts.append("устарел: " + ", ".join(audit.stale))
    if audit.unchecked:
        parts.append(f"коммит не проверен: {audit.unchecked}")
    suffix = "  — " + "; ".join(parts) if parts else ""
    return f"  {audit.page}  {audit.date.isoformat()}  {(report.today - audit.date).days} дн.{suffix}"


def build(report: Report, scan: Scan, groups: Groups, neighbour_line: str) -> List[str]:
    if report.in_git:
        check_local_ignored(report)
    if not report.in_git and scan.audits:
        report.notes.append("проверка по коммиту пропущена: проект вне git")
    out = [f"Landing-статус: {report.root}"] + report.notes + report.warnings
    blocks: List[List[str]] = []
    if not (report.root / "docs/landing").is_dir():
        blocks.append([NO_LANDING])
    else:
        if scan.audits:
            blocks.append(["Аудиты:"] + [audit_line(report, a) for a in sorted(scan.audits, key=lambda a: (a.date, a.page))])
        if scan.drafts:
            blocks.append([f"Черновики: {len(scan.drafts)}"])
        landing = len(groups.to_draft) + len(groups.drafted) + len(groups.non_text)
        if landing + len(groups.handoffs):
            blocks.append([
                "Находки:",
                f"  /landing  {landing} (к черновику: {len(groups.to_draft)}, черновик есть: {len(groups.drafted)}, "
                f"нужна правка вне текста: {len(groups.non_text)})",
                f"  передано в /seo  {len(groups.handoffs)}",
            ])
    if report.violations:
        blocks.append([f"Нарушения контракта ({len(report.violations)}):"] + [
            f"  {text}" for _, _, text in sorted(report.violations)])
    is_command, text = next_step(scan, groups)
    blocks.append([f"Следующая команда: `{text}`" if is_command else f"Следующая команда: {text}"])
    blocks.append([neighbour_line])
    for block in blocks:
        out += [""] + block
    return out


def iso_date(text: str) -> datetime.date:
    date = parse_date(text) if re.fullmatch(DATE, text) else None
    if date is None:
        raise argparse.ArgumentTypeError(f"не дата YYYY-MM-DD: {text}")
    return date


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Landing-page conversion status of a project, read-only.")
    ap.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    ap.add_argument("--today", type=iso_date, help="date staleness is measured from; default: local today")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--next", action="store_true", help="print the next /landing command as one line")
    mode.add_argument("--handoffs", action="store_true", help="print the findings owned by /seo as JSON Lines")
    args = ap.parse_args(argv)
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    root, in_git, note = find_root(args.root.resolve() if args.root else None)
    report = Report(root, args.today or datetime.date.today(), in_git)
    if note:
        report.notes.append(note)
    scan = scan_project(report)
    groups = group_findings(scan)
    if args.handoffs:
        lines = handoff_lines(groups)
        if lines:
            print("\n".join(lines))
    elif args.next:
        is_command, text = next_step(scan, groups)
        print(text if is_command else f"/landing: {text}")
    else:
        neighbour_line = Neighbour(NEIGHBOUR, root, report.today).next_line()
        print("\n".join(build(report, scan, groups, neighbour_line)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
