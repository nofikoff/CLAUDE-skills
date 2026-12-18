#!/usr/bin/env python3
"""seo_status — the `status` mode of /seo: what SEO work a project holds, read-only.

Layout and value rules: ../references/contract.md. The output format is pinned by
../tests/test_seo_status.py.

Usage: seo_status.py [--root DIR] [--today YYYY-MM-DD] [--next]
Exit codes: 0 report printed, findings included · 2 usage error or an unexpected failure (one masked line on stderr).
Everything printed passes the mask of deny.txt, as the output of seo_article.py does (run_masked).
"""
import argparse
import contextlib
import datetime
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple, Type

import audit_file
import brief_file
import catalog
import core_file
import domain_file
import gsc_file
import map_file
import serp_file

POSITIONS_MAX_AGE_DAYS = 30
BRIEF_MAX_AGE_DAYS = 90
# Age, not commit: the audit measures the live site and Search Console (ADR-023 of ~/.claude).
AUDIT_MAX_AGE_DAYS = 30

DATE = r"\d{4}-\d{2}-\d{2}"
GEO = r"[a-z0-9]+(?:_[a-z0-9]+)*"
POSITIONS_NAME = re.compile(rf"({DATE})-({GEO})\.csv")

# A file under each raw-snapshot directory: a rule ignoring only some extensions would pass a directory probe.
LOCAL_PROBES = ("docs/_local/seo/serp/probe.json", "docs/_local/seo/positions/probe.csv", "docs/_local/seo/site/probe.csv",
                "docs/_local/seo/gsc/probe.csv", "docs/_local/seo/loads/probe.csv")
GIT_TIMEOUT = 10

CHAIN_DONE = "цепочка пройдена; links — по решению автора"

NEIGHBOUR = "landing"
NEIGHBOUR_TIMEOUT = 5
HANDOFF_KEYS = ("page", "block", "problem", "severity", "command")


class Report:
    def __init__(self, root: Path, today: datetime.date):
        self.root = root
        self.today = today
        self.notes: List[str] = []
        self.warnings: List[str] = []
        self.violations: List[Tuple[str, int, str]] = []

    def violation(self, rel: str, reason: str, line: Optional[int] = None, field: Optional[str] = None):
        # techdebt: docs/techdebt/2026-10-12-landing-status-prints-raw-project-text.md
        head = rel + (f":{line}" if line else "") + (f" {field}" if field else "")
        self.violations.append((rel, line or 0, f"{head} — {reason}"))


def parse_date(text: str) -> Optional[datetime.date]:
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def git(cwd: Path, *args: str) -> Optional[subprocess.CompletedProcess]:
    # Optional locks off: even a read-only git call may otherwise refresh the project's index.
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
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


def parse_handoffs(stdout: str) -> Optional[List[Dict[str, str]]]:
    """The neighbour's JSON Lines (../../landing/references/contract.md §Handoffs); None unless every line is an object with the five keys."""
    lines = stdout.split("\n")
    if lines[-1] == "":
        lines.pop()
    found = []
    for line in lines:
        try:
            obj = json.loads(line)
        except ValueError:
            return None
        if not isinstance(obj, dict) or not all(isinstance(obj.get(k), str) for k in HANDOFF_KEYS):
            return None
        found.append(obj)
    return found


class Neighbour:
    """The sibling skill's status script, called under one time budget shared by every call of a run."""

    def __init__(self, name: str, root: Path, today: datetime.date):
        self.name = name
        self.script = Path(__file__).resolve().parents[2] / name / "scripts" / f"{name}_status.py"
        self.args = ["--root", str(root), "--today", today.isoformat()]
        self.deadline: Optional[float] = None
        self.failure: Optional[str] = None

    def fail(self, reason: str) -> Optional[str]:
        self.failure = reason
        return None

    def run(self, flag: str) -> Optional[str]:
        """stdout of the neighbour called with `flag`; None after the first failure, whose reason stays in `failure`."""
        if self.failure:
            return None
        if not self.script.is_file():
            return self.fail("не установлен")
        now = time.monotonic()
        if self.deadline is None:
            self.deadline = now + NEIGHBOUR_TIMEOUT
        remaining = self.deadline - now
        if remaining <= 0:
            return self.fail(f"не ответил за {NEIGHBOUR_TIMEOUT} с")
        try:
            r = subprocess.run([sys.executable, str(self.script), flag, *self.args], capture_output=True, text=True,
                               timeout=remaining)
        except subprocess.TimeoutExpired:
            return self.fail(f"не ответил за {NEIGHBOUR_TIMEOUT} с")
        except UnicodeDecodeError:
            return self.fail("ответ не по формату")
        except OSError:
            return self.fail("не установлен")
        if r.returncode != 0:
            return self.fail(f"завершился с кодом {r.returncode}")
        return r.stdout

    def handoffs(self) -> List[Dict[str, str]]:
        out = self.run("--handoffs")
        found = parse_handoffs(out) if out is not None else None
        if out is not None and found is None:
            self.fail("ответ не по формату")
        return found or []

    def next_line(self) -> str:
        """The last line of the full status: the neighbour's `--next` line as it came, or one note for the run's first failure."""
        out = self.run("--next")
        if out is not None:
            line = out[:-1] if out.endswith("\n") else out
            if line.strip() and "\n" not in line:
                return f"Соседний скилл: {line}"
            self.fail("ответ не по формату")
        return f"Соседний скилл: /{self.name} недоступен — {self.failure}"


def check_local_ignored(report: Report):
    root = report.root
    if not all(_ignored(root, probe) for probe in LOCAL_PROBES):
        report.warnings.append("предупреждение: docs/_local/ не исключён из git — сырые снимки попадут в историю")
    r = git(root, "ls-files", "--", "docs/_local/seo")
    if r and r.returncode == 0 and r.stdout.strip():
        report.warnings.append("предупреждение: в git уже есть файлы под docs/_local/seo/")


def _ignored(root: Path, path: str) -> bool:
    r = git(root, "check-ignore", "-q", "--no-index", "--", path)
    return bool(r and r.returncode == 0)


def entries(directory: Path) -> List[Path]:
    """Files of a contract directory; dotfiles are OS litter (.DS_Store), not contract entries."""
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if not p.name.startswith("."))


def read_text(path: Path, rel: str, report: Report) -> Optional[str]:
    try:
        return path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        report.violation(rel, "нечитаем: не UTF-8")
    except OSError as e:
        report.violation(rel, f"нечитаем: {e.strerror or e}")
    return None


def rel_of(report: Report, path: Path) -> str:
    return path.relative_to(report.root).as_posix()


def check_plain(report: Report, rel: str) -> bool:
    path = report.root / rel
    if not path.is_file():
        return False
    read_text(path, rel, report)
    return True


def check_domain(report: Report) -> Tuple[str, bool, Optional[Set[str]]]:
    """(text for the Results line, whether the domain step is closed, tracked languages; None without a readable file)."""
    rel = "docs/seo/domain.md"
    path = report.root / rel
    if not path.is_file():
        return "нет", False, None
    text = read_text(path, rel, report)
    if text is None:
        return "нечитаем", False, None
    domain = domain_file.parse(text)
    domain_file.check(domain, report.root, report.today)
    for line, field, reason in domain.findings:
        report.violation(rel, reason, line or None, field)
    geos = len(domain.valid_rows("Geography"))
    langs = domain_file.langs(domain)
    return f"географий: {geos}, языков: {len(langs)}", geos > 0 and len(langs) > 0, langs


def check_map(report: Report, langs: Optional[Set[str]], core: core_file.Core) -> Tuple[str, Optional[map_file.MapFile]]:
    """(text for the Results line, the map as it parsed — with its findings, if any; None for a map that is absent or unreadable)."""
    path = report.root / map_file.REL
    if not path.is_file():
        return "нет", None
    text = read_text(path, map_file.REL, report)
    if text is None:
        return "нечитаем", None
    m = map_file.parse(text)
    readable_core = core if core.state in ("rows", "header_only") else None
    map_file.check(m, report.root, report.today, langs, readable_core)
    for line, field, reason in m.findings:
        report.violation(map_file.REL, reason, line or None, field)
    pages, published, links = map_file.summary(m)
    return f"страниц: {pages} (опубликовано: {published}), связей: {links}", m


def check_core(report: Report) -> core_file.Core:
    core = core_file.read(report.root)
    for line, field, reason in core.findings:
        report.violation(core_file.REL, reason, line or None, field)
    return core


def check_markdown_dir(report: Report, rel_dir: str) -> List[Tuple[str, Path]]:
    """Valid `<slug>.md` entries as (slug, path); everything else is a naming violation."""
    found = []
    for p in entries(report.root / rel_dir):
        m = brief_file.SLUG_MD.fullmatch(p.name)
        if not (m and p.is_file()):
            report.violation(rel_of(report, p), "имя не по шаблону <slug>.md")
            continue
        found.append((m.group(1), p))
    return found


def path_label(root: Path, path: Path) -> str:
    """A path from the project root; the file of a working copy outside the project keeps its absolute path."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def worktrees(root: Path) -> List[Path]:
    """Every working copy of the project's repository, the main one first; empty outside git (then `locate` reads the root alone)."""
    r = git(root, "worktree", "list", "--porcelain")
    return brief_file.worktree_roots(r.stdout) if r is not None and r.returncode == 0 else []


def elsewhere(report: Report, found: List[brief_file.Found]) -> List[brief_file.Found]:
    return [f for f in found if f.root.resolve() != report.root.resolve()]


def count_files(report: Report, label: str, pages: Dict[str, List[brief_file.Found]]) -> str:
    """The Results text for the briefs or drafts of every working copy; the ones outside the current copy are counted apart."""
    found = [f for copies in pages.values() for f in copies]
    other = len(elsewhere(report, found))
    return count_or_none(label, len(found)) + (f" (в других рабочих копиях: {other})" if other else "")


def check_articles(report: Report, located: brief_file.Located, m: Optional[map_file.MapFile], core: core_file.Core) -> List[str]:
    """Violations of the briefs and drafts of every working copy and the lines of «Статьи в работе», one per page.

    The step of a page is brief_file.step, the function the CLI uses too, from the map status of the copy that carries
    the work (Located.status_row). A brief is checked without the network: check-brief touches none. deny.txt missing is
    one violation for the project, not one per brief.
    """
    for rel in ("docs/seo/briefs", "docs/seo/drafts"):
        check_markdown_dir(report, rel)
    for rel, reason in located.findings:
        report.violation(rel, reason)
    deny = brief_file.read_deny(report.root)
    if located.briefs and deny is None:
        report.violation(brief_file.DENY_REL, "нет файла запретных строк")
    pages = [r for r in m.valid_rows("Pages") if r.cells["kind"] in map_file.KB_KINDS] if m is not None else []
    parsed: Dict[Path, brief_file.Brief] = {}
    unreadable: Set[Path] = set()
    for cluster, copies in sorted(located.briefs.items()):
        for found in copies:
            label = path_label(report.root, found.path)
            text = read_text(found.path, label, report)
            if text is None:
                unreadable.add(found.path)
                continue
            brief = parsed[found.path] = brief_file.parse(text)
            candidates = [r for r in pages if r.cells["cluster"] == cluster]
            row = next((r for r in candidates if brief.page and (r.cells["page"], r.cells["lang"]) == brief.page[:2]),
                       candidates[0] if candidates else None)
            brief_file.check(brief, row, m if m is not None else map_file.parse(""), core, report.root, report.today,
                             deny or [], found.path.name)
            for line, field, reason in brief.findings:
                report.violation(label, reason, line or None, field)
    addresses = {brief_file.draft_slug(r.cells["url"]) for r in m.valid_rows("Pages")} if m is not None else set()
    for slug, copies in sorted(located.drafts.items()):
        for found in copies:
            label = path_label(report.root, found.path)
            read_text(found.path, label, report)
            if slug not in addresses:
                report.violation(label, "имя не совпадает ни с одним адресом карты")
    lines = []
    for r in pages:
        v = r.cells
        slug = brief_file.draft_slug(v["url"])
        briefs, drafts = located.briefs.get(v["cluster"], []), located.drafts.get(slug, []) if slug else []
        if (not briefs and not drafts) or (briefs and briefs[0].path in unreadable):
            continue  # nothing started, or the violation above names the file nobody can read
        brief = parsed[briefs[0].path] if briefs else None
        carrying = located.status_row(r)
        s = brief_file.step(carrying, brief, bool(drafts), report.today, BRIEF_MAX_AGE_DAYS)
        if s.violation:
            report.violation(path_label(report.root, drafts[0].path), s.violation)
        parts = [f"{v['page']} · {v['lang']} — шаг {s.name}"]
        if brief is None:
            parts.append("требований нет")
        else:
            age = f"{brief.date.isoformat()} ({(report.today - brief.date).days} дн.)" if brief.date else "без даты"
            answered, required = brief_file.interview_progress(brief)
            _, _, claims, confirmed = brief_file.summary(brief)
            parts += [f"требования {age}", f"интервью {answered}/{required}", f"утверждений confirmed {confirmed} из {claims}"]
        parts += [f"черновик {'есть' if drafts else 'нет'}", f"карта {carrying.cells['status']}"]
        if s.stale:
            parts.append(f"требования устарели (порог {BRIEF_MAX_AGE_DAYS}): обновить Queries и Serp")
        copies = sorted({path_label(report.root, f.root) for f in elsewhere(report, briefs[:1] + drafts[:1])})
        if copies:
            parts.append("рабочая копия " + ", ".join(copies))
        lines.append("  " + " · ".join(parts))
    return lines


def check_serp(report: Report) -> Tuple[int, List[Tuple[str, int]]]:
    count, partial = 0, []
    for p in entries(report.root / serp_file.SNAPSHOT_DIR):
        rel = rel_of(report, p)
        snap = serp_file.read(p) if p.is_file() else None
        if snap is None or (None, serp_file.NAME_RULE) in snap.findings:
            report.violation(rel, serp_file.NAME_RULE)
            continue
        count += 1
        for field, reason in snap.findings:
            report.violation(rel, reason, field=field)
        if snap.partial_depth is not None:
            partial.append((rel, snap.partial_depth))
    return count, partial


def check_gsc(report: Report) -> Dict[str, datetime.date]:
    """Latest Search Console snapshot per site; names, columns and values checked by gsc_file."""
    latest: Dict[str, datetime.date] = {}
    for p in entries(report.root / gsc_file.SNAPSHOT_DIR):
        rel = rel_of(report, p)
        snap = gsc_file.read(p) if p.is_file() else None
        if snap is None or (0, None, gsc_file.NAME_RULE) in snap.findings:
            report.violation(rel, gsc_file.NAME_RULE)
            continue
        for line, field, reason in snap.findings:
            report.violation(rel, reason, line or None, field)
        m = gsc_file.NAME.fullmatch(p.name)
        date, site = parse_date(m.group(1)), m.group(2)
        if site not in latest or date > latest[site]:
            latest[site] = date
    return latest


def check_audits(report: Report) -> Tuple[int, Dict[str, datetime.date]]:
    """(readable audit files, latest date per group); schema checked by audit_file."""
    count = 0
    latest: Dict[str, datetime.date] = {}
    for p in entries(report.root / audit_file.DIR):
        rel = rel_of(report, p)
        m = audit_file.NAME.fullmatch(p.name)
        date = parse_date(m.group(1)) if m else None
        if not (date and p.is_file()):
            report.violation(rel, audit_file.NAME_RULE)
            continue
        text = read_text(p, rel, report)
        if text is None:
            continue
        count += 1
        audit = audit_file.parse(text)
        audit_file.check(audit, p.name, report.today, list(catalog.GROUPS))
        for line, field, reason in audit.findings:
            report.violation(rel, reason, line or None, field)
        group = m.group(2)
        if group not in latest or date > latest[group]:
            latest[group] = date
    return count, latest


def check_positions(report: Report) -> Tuple[int, Dict[str, datetime.date]]:
    """(readable snapshots, latest date per geo)."""
    count = 0
    latest: Dict[str, datetime.date] = {}
    for p in entries(report.root / "docs/_local/seo/positions"):
        rel = rel_of(report, p)
        m = POSITIONS_NAME.fullmatch(p.name)
        date = parse_date(m.group(1)) if m else None
        if not (date and p.is_file()):
            report.violation(rel, "имя не по шаблону YYYY-MM-DD-<geo>.csv")
            continue
        if read_text(p, rel, report) is None:
            continue
        count += 1
        geo = m.group(2)
        if geo not in latest or date > latest[geo]:
            latest[geo] = date
    return count, latest


def next_mode(domain: bool, core: core_file.Core, clean_map: Optional[map_file.MapFile], positions: bool,
              competitors: bool, started: Optional[str] = None, status_of=None) -> str:
    """The chain of ../references/contract.md: content first, measurement after; `started` is a page with a brief, taken before a new one.

    `status_of` is the status of a page row where the working copy that carries the page knows it better than the map read here.
    """
    if not domain:
        return "`domain`"
    if core.state != "rows":
        return "`core`"
    if clean_map is None or not map_file.has_kb_page(clean_map):
        return "`map`"
    if not map_file.experts_ready(clean_map):
        return "`expert`"
    page = started or map_file.next_article(clean_map, status_of)
    if page:
        return f"`article {page}`"
    if not positions:
        return "`positions`"
    if not competitors:
        return "`competitors`"
    return CHAIN_DONE


def age_line(report: Report, key: str, date: datetime.date, threshold: int) -> str:
    age = (report.today - date).days
    stale = f"  — устарел, порог {threshold}" if age > threshold else ""
    return f"  {key}  {date.isoformat()}  {age} дн.{stale}"


def presence(found: bool, rel: str) -> str:
    return f"{rel} — {'есть' if found else 'нет'}"


def count_or_none(label: str, n: int) -> str:
    return f"{label}: {n if n else 'нет'}"


CORE_STATE = {
    "absent": "нет",
    "unreadable": "нечитаем",
    "no_column": "без обязательных колонок",
    "header_only": "только заголовок",
}


def build(report: Report, in_git: bool, handoffs: List[Dict[str, str]],
          neighbour_line: Optional[str] = None) -> Tuple[List[str], str]:
    """(lines of the full status, the next mode as `next_mode` names it); the neighbour's line, if given, comes last."""
    if in_git:
        check_local_ignored(report)
    domain_text, domain, langs = check_domain(report)
    competitors = check_plain(report, "docs/seo/competitors.md")
    links = check_plain(report, "docs/seo/links.md")
    core = check_core(report)
    map_text, parsed_map = check_map(report, langs, core)
    clean_map = parsed_map if parsed_map is not None and not parsed_map.findings else None
    located = brief_file.locate(report.root, worktrees(report.root) if in_git else [])
    articles = check_articles(report, located, parsed_map, core)
    serp_count, partial = check_serp(report)
    gsc = check_gsc(report)
    positions_count, positions = check_positions(report)
    audits_count, audits = check_audits(report)

    out = [f"SEO-статус: {report.root}"] + report.notes + report.warnings
    blocks: List[List[str]] = []
    nothing = not (report.root / "docs/seo").is_dir() and not serp_count and not positions and not gsc
    if nothing:
        blocks.append(["docs/seo/ нет — результатов SEO-работы в проекте нет."])
    else:
        core_text = f"строк: {core.rows}" if core.state == "rows" else CORE_STATE[core.state]
        blocks.append([
            "Результаты:",
            f"  {'domain':<13} docs/seo/domain.md — {domain_text}",
            f"  {'core':<13} docs/seo/core.csv — {core_text}",
            f"  {'map':<13} {map_file.REL} — {map_text}",
            f"  {'briefs':<13} {count_files(report, 'файлов требований', located.briefs)}",
            f"  {'drafts':<13} {count_files(report, 'черновиков', located.drafts)}",
            f"  {'positions':<13} {count_or_none('снимков позиций', positions_count)}",
            f"  {'competitors':<13} {presence(competitors, 'docs/seo/competitors.md')}",
            f"  {'links':<13} {presence(links, 'docs/seo/links.md')}",
            f"  {'audits':<13} {count_or_none('аудитов', audits_count)}",
        ])
    if positions:
        blocks.append(["Снимки позиций:"] + [
            age_line(report, geo, positions[geo], POSITIONS_MAX_AGE_DAYS) for geo in sorted(positions)])
    if articles:
        blocks.append(["Статьи в работе:"] + articles)
    if audits:
        blocks.append(["Аудиты:"] + [
            age_line(report, group, audits[group], AUDIT_MAX_AGE_DAYS) for group in sorted(audits)])
    if gsc:
        blocks.append(["Снимки Search Console:"] + [
            f"  {site}  {gsc[site].isoformat()}  {(report.today - gsc[site]).days} дн." for site in sorted(gsc)])
    if partial:
        blocks.append(["Частичные снимки выдачи:"] + [f"  {rel}  глубина {depth}" for rel, depth in sorted(partial)])
    if handoffs:
        # techdebt: docs/techdebt/2026-10-12-landing-status-prints-raw-project-text.md
        blocks.append([f"Передано из /{NEIGHBOUR} ({len(handoffs)}):"] + [
            f"  {h['page']} · {h['block']} — {h['problem']} → `{h['command']}`" for h in handoffs])
    if report.violations:
        blocks.append([f"Нарушения контракта ({len(report.violations)}):"] + [
            f"  {text}" for _, _, text in sorted(report.violations)])
    started = brief_file.started_page(clean_map, located) if clean_map is not None else None
    step = next_mode(domain, core, clean_map, bool(positions), competitors, started, lambda r: located.status_row(r).cells["status"])
    blocks.append([f"Следующий режим: {step}"])
    if neighbour_line:
        blocks.append([neighbour_line])
    for block in blocks:
        out += [""] + block
    return out, step


def next_line(step: str) -> str:
    """The `--next` form of a `next_mode` result: the skill's name first, so the line reads without its context."""
    return f"/seo: {step}" if step == CHAIN_DONE else f"/seo {step.strip('`')}"


def iso_date(text: str) -> datetime.date:
    date = parse_date(text) if re.fullmatch(DATE, text) else None
    if date is None:
        raise argparse.ArgumentTypeError(f"не дата YYYY-MM-DD: {text}")
    return date


def run_masked(command: Callable[[], int], deny: Optional[List[str]], expected: Tuple[Type[Exception], ...] = ()) -> int:
    """The exit code of `command`, with everything it prints passed through brief_file.mask_deny: stdout, and the message of a failure.

    A check echoes ids, anchors, file names and working copy paths of the files it reads, and any of them may hold an entry
    of deny.txt, which must not reach the session log. A CLI that reads project files returns through here, so none can forget the mask.
    A failure ends in code 2 with one line on stderr instead of a traceback, whose text the mask would not reach: an exception of
    `expected` (a usage error) is that line as it is, any other one adds its type.
    """
    out = io.StringIO()
    message = None
    code = 0
    try:
        with contextlib.redirect_stdout(out):
            code = command()
    except expected as e:
        message = str(e)
    except Exception as e:
        message = f"непредвиденная ошибка {type(e).__name__}: {e}"
    sys.stdout.write(brief_file.mask_deny(out.getvalue(), deny))
    if message is None:
        return code
    print(brief_file.mask_deny(message, deny), file=sys.stderr)
    return 2


def print_status(args: argparse.Namespace, root: Path, in_git: bool, note: Optional[str]) -> int:
    report = Report(root, args.today or datetime.date.today())
    if note:
        report.notes.append(note)
    if args.next:
        print(next_line(build(report, in_git, [])[1]))
        return 0
    neighbour = Neighbour(NEIGHBOUR, root, report.today)
    handoffs = neighbour.handoffs()
    line = neighbour.next_line()
    # Either call failing voids the answer: a block built from half a neighbour would sit beside a note saying it is unavailable.
    print("\n".join(build(report, in_git, [] if neighbour.failure else handoffs, line)[0]))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SEO status of a project, read-only.")
    ap.add_argument("--root", type=Path, help="project root; default: git toplevel of the cwd, else the cwd")
    ap.add_argument("--today", type=iso_date, help="date staleness is measured from; default: local today")
    ap.add_argument("--next", action="store_true", help="print the next mode as one line, without calling the neighbour skill")
    args = ap.parse_args(argv)
    if args.root is not None and not args.root.is_dir():
        ap.error(f"--root не каталог: {args.root}")
    # techdebt: docs/techdebt/2026-11-09-seo-article-mode.md
    root, in_git, note = find_root(args.root.resolve() if args.root else None)
    return run_masked(lambda: print_status(args, root, in_git, note), brief_file.read_deny(root))


if __name__ == "__main__":
    sys.exit(main())
