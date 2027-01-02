#!/usr/bin/env python3
"""Run data → report for /review2 and /review2-full (contract: ../references/report.md).

The model writes prose into agent envelopes and decisions.json; this module owns everything a
reader or a parser relies on: the summary table, the contract literals, the counts, the coverage,
the hypothesis verdict transitions and the header SHA. A number the model typed can disagree with
the table it typed; a number computed from the same records cannot.

Usage (cwd = root of the reviewed repository):
  review_run.py init --mode M --scope K --report PATH [--base B] [--ref R] [--prev PATH] [--paths-from FILE|-]
  review_run.py shard --role R --files-from FILE
  review_run.py check --report PATH
  review_run.py render --report PATH

The run directory is <report dir>/.review2-run/: it inherits the report's gitignore, so a review
never leaves the reviewed tree dirty.

Exit codes: 0 ok · 2 bad input · 3 contract violation · 4 HEAD moved since init.
"""
import argparse
import fnmatch
import importlib.util
import json
import posixpath
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

EXIT_INPUT = 2
EXIT_CONTRACT = 3
EXIT_HEAD = 4

RUN_DIR = ".review2-run"
ROLES_PATH = Path(__file__).with_name("roles.json")
# The ADR header parser and path selection belong to the ADR contract's owner, not to review.
ADR_AFFECTS = Path(__file__).resolve().parents[2] / "docs-for-agents" / "scripts" / "adr_affects.py"
CONTRACT_SEAM = Path(__file__).resolve().with_name("contract_seam.py")
SEVERITIES = ("Critical", "High", "Medium", "Low")
# Words agents use outside the four levels; any other word is refused rather than guessed.
SEVERITY_ALIASES = {"nit": "Low"}
CH = ("Critical", "High")

# Contract literals — parsed by orchestrate-plan R2 and review-fix, guarded by check-contract.sh.
SEC_SUMMARY = "Сводная таблица"
SEC_CRITICAL = "Критические проблемы"
SEC_IMPLEMENTED = "Что реализовано"
SEC_GOOD = "Что сделано хорошо"
SEC_IMPROVEMENTS = "Улучшения"
SEC_HYPOTHESES = "Гипотезы"
SEC_KNOWLEDGE = "Знания без дома"
SEC_DRIFT = "Расхождение с документацией"
SEC_NOT_A_PROBLEM = "Что здесь НЕ проблема"
SEC_EDGE = "Edge Cases для тестов"
SEC_COVERAGE = "Покрытие"
SEC_PRE_EXISTING = "Старые ошибки вне diff"
SEC_SANITY = "Sanity Check"
SEC_CONTRACT_LINE = "Архитектурный контракт"
SEC_DEBATE = "Спорные предложения (DEBATE)"
SEC_SIBLING = "Для соседнего репо"
SIB_FIX = "Правка у соседа"
SIB_UNKNOWN = "Сторона не определена — решает автор"
CONTRACT_LINE = "Шов:"
TABLE_QUICK = "| # | File | Issue | Criticality | Fix |"
TABLE_FULL = "| # | File | Issue | Agent | Confidence | Criticality | Fix |"
RECEIPT_PREFIX = "Отчёт:"
RENDER_REFUSED = "Сборка отчёта отклонена:"
TOOLING_LITERAL = "tooling не запускался (lint/type-check/tests — на авторе)"
NOT_CONVERGED = "Раунд один, сходимость не доказана."
FIX_UNCONFIRMED_ISSUE = "исправление не подтверждено исполнением: нужен тест через"
# «Гипотезы» only: R2 reads the Criticality and Issue cells of «Сводная таблица», nobody reads this one.
VERDICT_ICON = {"CLEAN": "🟢", "BROKEN": "🔴", "INCONCLUSIVE": "🟡", "UNCHECKED": "⚪"}

TAG_ORDER = ("security", "contract", "semantics", "disputed", "fix-unconfirmed", "fix-broken", "verified", "unverified", "clarified")

# The lowest confidence a finder's finding enters the table with, per mode; the one home of these numbers. Quick has none.
THRESHOLDS = {
    "deep": {"Critical": 50, "High": 65, "Medium": 75, "Low": 75},
    "final": {"Critical": 60, "High": 70, "Medium": 80, "Low": 85},
}
# Clears the Critical bar of both modes and the High bar of neither (verify.md §Verdicts).
UNVERIFIABLE_CAP = 60
# Lowers the number a Critical/High shows while its question has no answer; the bar is measured before it.
UNCONFIRMED_CAP = 69
# Serious defects older than the diff that one agent may name (common.md §What counts as a finding).
PRE_EXISTING_CAP = 3
# Cut findings named per file in «Покрытие»; the .json record next to the report keeps them all.
CUT_SHOWN = 5
HYPOTHESIS_CAP = {"quick": 6, "deep": 12}
# Quick on a branch with a spec package, on the escalation trigger and without an explicit prev (ADR-070).
WIDENED_CAP = HYPOTHESIS_CAP["deep"]
WIDENED_LINE = "Гипотезы:"
EXTRACTOR_ID = "E"
# One checker takes at most two hypotheses (hypotheses.md §Checker prompt), so a lost one excuses no more.
CHECKER_LOAD = 2
SPEC_PATH_RE = re.compile(r"^specs/(\d{3,}-[^/]+)/")
SPEC_TRAILER_RE = re.compile(r"^Spec: (\d{3,})(-[\w-]+)?\s*$", re.M)
DISPOSITIONS = ("table", "not_a_problem", "below_threshold", "eliminated_by_author", "hypothetical_future", "debate")
FIX_SOURCES = ("prev-finding", "prev-claim", "fix-commit")
VERDICTS = {"checker": ("BROKEN", "CLEAN", "INCONCLUSIVE"), "skeptic": ("CONFIRMED", "REFUTED", "UNVERIFIABLE")}
# orchestrate-plan's review-fix subject carries a free scope, so the end-of-subject marker is what identifies it.
FIX_COMMIT_RE = re.compile(r"^fix\(review\)|\[plan: review\]\s*$")
# Every /orchestrate-plan commit carries it (ADR-025), so a plan step cannot write an author decision either.
PLAN_MARKER = "[plan: "
# Where R2 of /orchestrate-plan tells the author to record a decision that rejects a finding (ADR-057).
DECISION_CARRIERS = ("docs/adr/", "specs/")
DECIDED_RE = re.compile(r"^(?P<path>.+):(?P<line>[1-9]\d*)$")
DECISION_CLOSED = "закрыто решением автора"
# The built-in /code-review as quick's second finder (ADR-031): its items are never candidates — each is merged into
# a reader candidate or becomes a hypothesis with this source prefix.
CR_ROLE = "code-review"
CR_SOURCE = "code-review:"
# Held here, not by the built-in: its --max-findings is the author's sticky choice, never passed (hypotheses.md §Limits).
CR_HYPOTHESIS_CAP = 10
CR_LINE = "Второй finder:"
CR_ESCALATION_SUFFIX = " Второй finder уже отработал в этом прогоне; deep добавит ширину по категориям."
CR_SKIP_PREV = "повторный прогон с prev"
ESCALATION_HEAD = "Одного прохода мало для этого diff — рекомендую /review2-full deep"
SCOPE_TOKEN = {"uncommitted": "", "staged": " staged", "branch": " branch"}

# The half of SKILL.md Step 2's trigger a path alone decides (ADR-034); auth, payments and the like stay the
# session's judgement. One definition of a source file for every mode: common.md §Scale reads `source_files`.
SOURCE_EXT = frozenset("php ts tsx js jsx mjs vue svelte py go rb java kt scala rs cs swift c cc cpp h sql sh".split())
EXCLUDED_DIRS = frozenset(("vendor", "node_modules", "dist", "build", ".next", "coverage",
                           "tests", "test", "__tests__", "spec"))
EXCLUDED_DIR_RUNS = (("public", "build"),)
EXCLUDED_NAMES = ("*_test.*", "*.test.*", "*.spec.*", "test_*.py", "*.min.js", "*.min.css", "*.generated.*",
                  "*.pb.go", "*_pb2.py")
# prisma/migrations is already a `migrations` segment.
MIGRATION_DIR = "migrations"
MIGRATION_DIR_RUNS = (("alembic", "versions"), ("db", "migrate"), ("db", "migration"))
ESCALATE_ABOVE_FILES = 20
# Brackets and parens count only as whole Next.js route tokens (`[id]`, `[[...slug]]`, `(group)`, `(..)x`), so a
# citation wrapped in `[...]` or `(...)` still reads its path without the delimiter.
SITE_RE = re.compile(r"((?:[\w./@-]|\[{1,2}(?:\.{3})?[\w-]+\]{1,2}|\((?:\.{1,3}|[\w-]+)\))+\.\w+):\d+")


class RunError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def fail(code, message):
    raise RunError(code, message)


def git(*args, check=True):
    proc = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        fail(EXIT_INPUT, f"git {' '.join(args)}: {proc.stderr.strip()}")
    return proc


def load_json(path, what):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail(EXIT_INPUT, f"{what} не найден: {path}")
    except json.JSONDecodeError as e:
        fail(EXIT_INPUT, f"{what} не разбирается как JSON ({path}): {e}")


def parse_envelope(text):
    """An envelope file holds either bare JSON or an agent reply ending in a ```json block."""
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass
    blocks = re.findall(r"```json\s*\n(.*?)```", text, flags=re.S)
    if not blocks:
        raise ValueError("нет JSON и нет блока ```json")
    return json.loads(blocks[-1])


def roles_data():
    return load_json(ROLES_PATH, "roles.json")


def run_dir_for(report):
    return Path(report).parent / RUN_DIR


# ---------------------------------------------------------------- init

def parse_v1_table(md):
    """Critical/High rows of «Сводная таблица» in a report that has no .json next to it."""
    rows, header, in_section = [], None, False
    for line in md.splitlines():
        if re.match(r"^#+\s", line):
            in_section = SEC_SUMMARY in line
            header = None
            continue
        if not in_section or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        try:
            crit = cells[header.index("Criticality")]
        except (ValueError, IndexError):
            crit = ""
        if any(s in crit for s in CH):
            rows.append({"kind": "prev-finding", "n": cells[0], "row": line.strip()})
    return rows


def resolve_prev(report_path, explicit):
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            fail(EXIT_INPUT, f"прошлый отчёт не найден: {explicit}")
        return path
    m = re.match(r"^\d{4}-\d{2}-\d{2}-review2-(.+)\.md$", report_path.name)
    if not m or not report_path.parent.is_dir():
        return None
    candidates = sorted(report_path.parent.glob(f"*-review2-{m.group(1)}.md"))
    return candidates[-1] if candidates else None


def read_prev(path):
    if path is None:
        return None, []
    sidecar = path.with_suffix(".json")
    if sidecar.is_file():
        rec = load_json(sidecar, "итоговая запись прошлого отчёта")
        seeds = [{"kind": "prev-finding", "n": f.get("n"), "id": f["id"], "issue": f.get("issue", ""),
                  "sites": f.get("sites", [])}
                 for f in rec.get("findings", [])
                 if f.get("disposition") == "table" and f.get("severity") in CH]
        return {"path": str(path), "format": "v2", "sha": rec.get("head_sha")}, seeds
    md = path.read_text(encoding="utf-8")
    sha = re.search(r"Состояние на коммите `([0-9a-f]{7,40})`", md)
    return {"path": str(path), "format": "v1", "sha": sha.group(1) if sha else None}, parse_v1_table(md)


def fix_commits(start):
    if not start:
        return []
    out = git("log", "--format=%H%x09%s", f"{start}..HEAD").stdout
    seeds = []
    for line in out.splitlines():
        sha, _, subject = line.partition("\t")
        if FIX_COMMIT_RE.search(subject):
            seeds.append({"kind": "fix-commit", "sha": sha, "subject": subject})
    return seeds


def load_adr_module():
    """The module imports on 3.9; only its glob matching needs 3.13, so path parsing works everywhere."""
    if not ADR_AFFECTS.is_file():
        raise ImportError(f"нет {ADR_AFFECTS}")
    spec = importlib.util.spec_from_file_location("adr_affects", ADR_AFFECTS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_SEAM = []


def load_contract_module():
    """contract_seam.py beside this script; loaded by path so review_run.py runs from any cwd."""
    if not _SEAM:
        spec = importlib.util.spec_from_file_location("contract_seam", CONTRACT_SEAM)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SEAM.append(mod)
    return _SEAM[0]


def contract_block(text, mode, base=None):
    """run.json's `contract` (../references/common.md §Contract sibling), None when the repo declares no sibling."""
    top = Path(git("rev-parse", "--show-toplevel").stdout.strip())
    try:
        return load_contract_module().resolve(top, scope_paths(text) if text is not None else None, mode, base)
    except Exception as e:  # noqa: BLE001 — FR-025: even a module that fails to load must not stop init
        return {"checked": False, "reason": f"модуль связки: {type(e).__name__}: {e}"}


def load_adr_affects():
    if sys.version_info < (3, 13):
        raise ImportError(f"Python {sys.version_info[0]}.{sys.version_info[1]}, отбору нужен 3.13+")
    return load_adr_module()


def read_paths(source):
    """The raw path list; a byte that is not UTF-8 survives as a surrogate rather than stopping init."""
    try:
        data = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
    except OSError as e:
        fail(EXIT_INPUT, f"--paths-from не читается: {e}")
    return data.decode("utf-8", errors="surrogateescape")


# Where the files live once the scope's diff is applied — the side drift compares against.
AFTER_DIFF = {"uncommitted": "worktree", "staged": "index", "branch": "commit", "since": "commit"}


def select_adrs(text, scope):
    """run.json fields for ADRs whose Affects cover the diff.

    Selection is an addition to the review, never a precondition: when it cannot run, the review
    goes on without it and the report says why.
    """
    out = {"adr_seeds": [], "adr_unmarked": None, "adr_errors": [], "affects_drift": []}
    if text is None:
        return out
    try:
        aa = load_adr_affects()
        paths = aa.path_list(text)
        corpus = aa.load_corpus(".")
        result = aa.match(corpus, paths)
        drift = aa.dead_by_diff(corpus, paths, aa.tracked_files(".", AFTER_DIFF.get(scope, "worktree")))
        selected = {"adr_seeds": result["matched"], "adr_unmarked": result["unmarked"],
                    "adr_errors": result["errors"], "affects_drift": drift}
        # run.json is written after the previous run is wiped; a non-UTF-8 path must fail here instead.
        json.dumps(selected, ensure_ascii=False).encode("utf-8")
    except (ImportError, OSError, SyntaxError) as e:
        return dict(out, adr_unavailable=str(e))
    except Exception as e:  # a defect inside the optional selection must not stop the review either
        return dict(out, adr_unavailable=f"{type(e).__name__}: {e}")
    return selected


def scope_paths(text):
    """The scope's paths, git's C-quoting undone by the ADR contract's own parser."""
    try:
        parse = load_adr_module().path_list
    except (ImportError, OSError, SyntaxError):
        parse = lambda t: [l.rstrip("\r") for l in t.split("\n") if l.strip()]  # noqa: E731
    return parse(text)


def has_run(dirs, run):
    n = len(run)
    return any(tuple(dirs[i:i + n]) == run for i in range(len(dirs) - n + 1))


def is_excluded(path):
    *dirs, name = path.split("/")
    if EXCLUDED_DIRS.intersection(dirs) or any(has_run(dirs, r) for r in EXCLUDED_DIR_RUNS):
        return True
    if any(fnmatch.fnmatchcase(name, p) for p in EXCLUDED_NAMES):
        return True
    stem, dot, ext = name.rpartition(".")
    return bool(dot) and stem.endswith("Test") and ext.lower() in SOURCE_EXT


def is_source(path):
    stem, dot, ext = path.rsplit("/", 1)[-1].rpartition(".")
    return bool(dot and stem) and ext.lower() in SOURCE_EXT and not is_excluded(path)


def is_migration(path):
    dirs = path.split("/")[:-1]
    return (MIGRATION_DIR in dirs or any(has_run(dirs, r) for r in MIGRATION_DIR_RUNS)) and not is_excluded(path)


def trigger_counts(paths):
    """(source file count, escalation reasons in receipt form): count first, then migration."""
    paths = list(dict.fromkeys(paths))
    sources = sum(1 for p in paths if is_source(p))
    migrations = [p for p in paths if is_migration(p)]
    reasons = []
    if sources > ESCALATE_ABOVE_FILES:
        reasons.append(f"больше {ESCALATE_ABOVE_FILES} исходных файлов ({sources})")
    if migrations:
        more = len(migrations) - 1
        reasons.append(f"миграция: {migrations[0]}" + (f" (+{more})" if more else ""))
    return sources, reasons


def own_commits(ref, base):
    """(rev-list arguments of the scope's own commits, whether a merge brought the base into the range)."""
    if not ref:
        return (["HEAD", "--not", base] if base else None), False
    # Work already inside its base — `since` on the integration branch itself — would leave nothing to read.
    foreign = bool(base and git("rev-list", "--merges", "-1", f"{ref}..HEAD", check=False).stdout.strip()
                   and git("rev-list", "-1", "HEAD", "--not", base, check=False).stdout.strip())
    return ["HEAD", "--not", ref] + ([base] if foreign else []), foreign


def spec_packages(paths, ref, base):
    """The branch's spec packages: the ones its own commits name in a `Spec:` trailer, else the ones the scope touches.

    A name counts only while its spec.md exists: a diff that retires a package has nothing left to check against.
    """
    named = []
    own, foreign = own_commits(ref, base)
    if own:
        # A commit of documents alone may prepare another package; the code under review is what the trailer must name.
        log = git("log", "--no-merges", "--full-history", "--format=%B", *own, "--", ".", ":(exclude)specs", ":(exclude)docs",
                  check=False).stdout
        for number, slug in SPEC_TRAILER_RE.findall(log):
            same = [d.name for d in Path("specs").glob(f"{number}-*")]
            # A number two packages share names neither (speckit-retire/scripts/gates.sh, G4).
            named += [number + slug] if slug else same if len(same) == 1 else []
    if foreign:
        mine = set(git("log", "--no-merges", "--full-history", "--name-only", "--format=", *own, "--", "specs",
                       check=False).stdout.splitlines())
        paths = [p for p in paths if p in mine]
    touched = [m.group(1) for m in map(SPEC_PATH_RE.match, paths) if m]
    for names in (named, touched):
        found = [n for n in dict.fromkeys(names) if (Path("specs") / n / "spec.md").is_file()]
        if found:
            return found
    return []


def init_summary(run):
    """What the session sees: seeds and drift by id only — the agents read the full form from the file."""
    brief = dict(run)
    brief["adr_seeds"] = [{"id": s["id"], "rank": s["rank"]} for s in run["adr_seeds"]]
    brief["affects_drift"] = [{"id": d["id"], "glob": d["glob"]} for d in run["affects_drift"]]
    if "contract" in run:
        brief["contract"] = {k: v for k, v in run["contract"].items() if k not in ("sibling_surface", "sibling_contract")}
    return brief


def cmd_init(a):
    head = git("rev-parse", "HEAD").stdout.strip()
    report = Path(a.report)
    report.parent.mkdir(parents=True, exist_ok=True)

    # Read before anything is written: in orchestrate-plan's loop prev and the new report share a path.
    prev_path = resolve_prev(report, a.prev)
    prev, seeds = read_prev(prev_path)
    if prev is not None:
        # Only an explicit prev is a re-review round; a discovered one is found by the first round too (ADR-031).
        prev["explicit"] = bool(a.prev)
        if prev["sha"]:
            anc = git("merge-base", "--is-ancestor", prev["sha"], "HEAD", check=False).returncode == 0
            prev["ancestor"] = anc
            if not anc:
                seeds = []
        else:
            prev["ancestor"] = "unknown"
    start = prev["sha"] if prev and prev.get("ancestor") is True else None
    if start is None and a.base:
        mb = git("merge-base", a.base, "HEAD", check=False)
        start = mb.stdout.strip() if mb.returncode == 0 else None
    seeds += fix_commits(start)
    prev_md = prev_path.read_text(encoding="utf-8") if prev_path and prev and prev.get("ancestor") is not False else None
    # Before the run directory is wiped: an unreadable path list must not leave it without run.json.
    # Read once — `-` is stdin, and a second read would count an empty list.
    text = read_paths(a.paths_from) if a.paths_from else None
    selection = select_adrs(text, a.scope)
    # null, not 0: a run started without the list was never counted (FR-016 keeps it on the old path).
    sources, reasons = trigger_counts(scope_paths(text)) if text is not None else (None, None)
    contract = contract_block(text, a.mode, a.base)

    run_dir = run_dir_for(report)
    if run_dir.exists():
        shutil.rmtree(run_dir)
    (run_dir / "envelopes").mkdir(parents=True)
    run = {
        "version": 2, "mode": a.mode,
        "scope": {"kind": a.scope, "base": a.base, "ref": a.ref},
        "head_sha": head, "dirty": a.scope in ("uncommitted", "staged"),
        "report_path": str(report), "date": date.today().isoformat(),
        "prev": prev, "fix_seeds": seeds,
        **selection,
        "source_files": sources,
    }
    if a.mode == "quick":
        run["escalation_auto"] = reasons
    if a.hypothesis_contract and a.mode != "final":
        # Same reason as code_review_contract below: no field, no widening and no floor (ADR-070).
        run["spec_packages"] = spec_packages(scope_paths(text), a.ref, a.base) if text is not None else None
    if contract is not None:
        run["contract"] = contract
    if a.code_review_contract:
        # Sessions read ~/.claude live: a run started by skill text that predates the role must not meet its guards.
        run["code_review_contract"] = True
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    if prev_md is not None:
        # The reader extracts «исправлено» claims from prose; the file itself may be overwritten later.
        (run_dir / "prev-report.md").write_text(prev_md, encoding="utf-8")
    print(json.dumps(init_summary(run), ensure_ascii=False))


# ---------------------------------------------------------------- shard

def module_of(path):
    parts = Path(path).parent.parts
    return "/".join(parts[:2]) if parts else "."


def shard_files(files, size, max_groups=None):
    ordered = sorted(files, key=lambda f: (module_of(f), f))
    if not size:
        return [ordered] if ordered else []
    if max_groups and len(ordered) > size * max_groups:
        size = -(-len(ordered) // max_groups)
    shards, cur = [], []
    for f in ordered:
        if len(cur) == size:
            shards.append(cur)
            cur = []
        cur.append(f)
    if cur:
        shards.append(cur)
    return shards


def cmd_shard(a):
    roles = roles_data()["roles"]
    if a.role not in roles:
        fail(EXIT_INPUT, f"неизвестная роль: {a.role}")
    try:
        files = [l.strip() for l in Path(a.files_from).read_text(encoding="utf-8").splitlines() if l.strip()]
    except FileNotFoundError:
        fail(EXIT_INPUT, f"список файлов не найден: {a.files_from}")
    spec = roles[a.role]
    # techdebt: docs/techdebt/2026-09-19-review2-full-finder-split-size.md
    out = [{"shard": i + 1, "files": s} for i, s in enumerate(shard_files(files, spec["shard"], spec.get("max_groups")))]
    print(json.dumps(out, ensure_ascii=False))


# ---------------------------------------------------------------- data assembly

def as_list(value):
    """An agent that has one thing to say may send it bare instead of in a list."""
    return value if isinstance(value, list) else [value] if value else []


class Run:
    """Everything render and check read, loaded once from .review2-run/."""

    def __init__(self, report):
        d = run_dir_for(report)
        if not d.is_dir():
            fail(EXIT_INPUT, f"нет рабочего каталога {d} — сначала init")
        self.dir = d
        self.run = load_json(d / "run.json", "run.json")
        self.dec = load_json(d / "decisions.json", "decisions.json")
        self.roles = roles_data()
        self.mode = self.run["mode"]
        self.envelopes = {}
        for p in sorted((d / "envelopes").glob("*.json")):
            if not re.match(r"^.+-\d+$", p.stem):
                fail(EXIT_CONTRACT, f"имя envelope не по форме <role>-<n>.json: {p.name}")
            try:
                self.envelopes[p.stem] = parse_envelope(p.read_text(encoding="utf-8"))
            except (ValueError, json.JSONDecodeError) as e:
                fail(EXIT_CONTRACT, f"envelope {p.name} не разбирается: {e}")

    @staticmethod
    def role_of(stem):
        return stem.rsplit("-", 1)[0]

    def by_role(self, role):
        return [(s, e) for s, e in self.envelopes.items() if self.role_of(s) == role]

    def primary(self):
        for role in ("reader", "extractor"):
            got = self.by_role(role)
            if got:
                return got[0][1]
        return {}

    def hypotheses(self):
        # Every shard extracts its own; reading only the first dropped the others' verdicts unseen. The extractor comes
        # first: a widened quick run has both, and the reader's list is then empty by contract (ADR-070).
        primary = next((r for r in ("extractor", "reader") if self.by_role(r)), None)
        out = [h for _, env in (self.by_role(primary) if primary else []) for h in env.get("hypotheses", [])]
        for _, env in self.by_role(CR_ROLE):
            out += env.get("hypotheses", [])
        return out

    def test_roots(self):
        envs = [env for role in ("reader", "extractor") for _, env in self.by_role(role)[:1]]
        return list(dict.fromkeys(r.rstrip("/") for env in envs for r in env.get("test_roots", []) if r.strip("/")))

    def findings(self):
        """Candidates from reader, finders and skeptics, id-scoped by envelope: shards reuse local ids.

        A skeptic's `findings` are the real defects it named beside a reason it refuted (verify.md §Verdicts).
        """
        out = []
        for stem, env in self.envelopes.items():
            role = self.role_of(stem)
            if role in ("checker", "extractor", CR_ROLE):
                continue
            for f in env.get("candidates", []) + env.get("findings", []):
                g = dict(f)
                g["id"] = f"{stem}:{f.get('id', '?')}"
                g["role"] = role
                if role == "security":
                    g["security"] = True
                out.append(g)
        return out

    def verdicts(self, role):
        out = {}
        for _, env in self.by_role(role):
            for v in env.get("verdicts", []):
                key = v.get("id") or v.get("target")
                if key:
                    out[key] = dict(v, verdict=str(v.get("verdict") or "").strip().upper(), raw_verdict=v.get("verdict"))
        return out

    def list_from_all(self, key):
        out = []
        for _, env in sorted(self.envelopes.items()):
            out += env.get(key, [])
        return out

    def pre_existing(self, paths):
        """What reader, finders and checkers met outside the diff: one entry per file and line, the first agent's words."""
        out, dropped = {}, 0
        for stem, env in self.envelopes.items():
            if self.role_of(stem) in ("extractor", "skeptic", CR_ROLE):
                continue
            entries = [e for e in as_list(env.get("pre_existing")) if e]
            dropped += len(entries[PRE_EXISTING_CAP:])
            for e in entries[:PRE_EXISTING_CAP]:
                if not isinstance(e, dict):
                    m = re.match(r"`?(\S+?\.\w+:\d[\d-]*)`?\s*[—:-]*\s*(.+)", str(e), flags=re.S)
                    e = {"site": m.group(1), "issue": m.group(2)} if m else {"issue": e}
                where = paths.site(str(e.get("site") or "").strip())
                out.setdefault(re.sub(r"(:\d+)[\d-]*$", r"\1", where) or str(e.get("issue")),
                               {"site": where, "issue": str(e.get("issue") or ""), "why": str(e.get("why") or ""), "agent": stem})
        return list(out.values()), dropped

    def uncovered(self, role):
        """(group number, what its agent says it left out) per envelope of the role that names anything."""
        out = []
        for stem, env in self.by_role(role):
            items = [str(i) for i in as_list(env.get("uncovered"))]
            if items:
                out.append((stem.rsplit("-", 1)[1], items))
        return out


# ---------------------------------------------------------------- check

def check_run(run):
    errors = []
    roles = run.roles["roles"]
    rank = run.roles["model_rank"]
    records = {}
    for r in run.dec.get("roles", []):
        name = r.get("role")
        if name not in roles:
            errors.append(f"неизвестная роль в decisions: {name}")
            continue
        if name in records:
            errors.append(f"роль {name} записана дважды")
        records[name] = r

    needed = [n for n, spec in roles.items() if run.mode in spec["modes"] and not spec.get("optional")]
    if run.hypotheses() and run.mode in roles["checker"]["modes"]:
        needed.append("checker")
    for n in needed:
        if n not in records:
            errors.append(f"роль режима {run.mode} без записи: {n}")

    for name, r in records.items():
        spec = roles[name]
        status = r.get("status")
        if status == "skipped":
            if not str(r.get("reason", "")).strip():
                errors.append(f"роль {name} пропущена без причины")
            continue
        if status == "failed" and spec.get("optional"):
            if not str(r.get("reason", "")).strip():
                errors.append(f"роль {name}: failed без причины")
            continue
        if status != "dispatched":
            allowed = "dispatched, skipped или failed" if spec.get("optional") else "dispatched или skipped"
            errors.append(f"роль {name}: status должен быть {allowed}, а не {status!r}")
            continue
        if not r.get("dispatches"):
            errors.append(f"роль {name} dispatched без записей dispatch")
        for d in r.get("dispatches", []):
            model = d.get("model")
            if spec["floor"] is None:
                pass  # a built-in skill picks its own model; coverage says the floor does not apply
            elif model not in rank:
                errors.append(f"роль {name}: неизвестная модель {model!r}")
            elif rank[model] < rank[spec["floor"]]:
                errors.append(f"роль {name}: модель {model} ниже пола {spec['floor']}")
            if d.get("profile") != spec["profile"]:
                errors.append(f"роль {name}: профиль {d.get('profile')!r}, а по roles.json {spec['profile']!r}")
    errors += code_review_guard(run, records)
    if widened(run):
        extracted = run.by_role("extractor")
        if (records.get("extractor") or {}).get("status") != "dispatched" or not extracted:
            errors.append(f"лимит гипотез расширен до {WIDENED_CAP} ({widened(run)}), а их список без envelope extractor — "
                          f"запусти extractor и запиши dispatched")
        # Verdicts are matched by id alone: an extractor sent late, after the reader's H1 was checked, must not inherit it.
        alien = [str(h.get("id")) for _, env in extracted for h in env.get("hypotheses", [])
                 if not str(h.get("id")).startswith(EXTRACTOR_ID)]
        if alien:
            errors.append(f"в quick id extractor начинаются с {EXTRACTOR_ID}, а пришли {', '.join(alien)} — "
                          f"верни envelope агенту на перенумерацию")
    return errors, records


def trigger_counted(run):
    """A quick run under the role's contract whose init counted the scope (ADR-034); others keep ADR-032's guard."""
    return (run.mode == "quick" and bool(run.run.get("code_review_contract"))
            and isinstance(run.run.get("escalation_auto"), list))


def escalation(run):
    """(line to print or None, init's reasons): the session's line, completed with init's missing reasons."""
    line = run.dec.get("escalation") or None
    if not trigger_counted(run):
        return line, []
    auto = run.run["escalation_auto"]
    if line is None:
        if not auto:
            return None, auto
        scope = run.run.get("scope") or {}
        token = SCOPE_TOKEN.get(scope.get("kind"), f" since {scope.get('ref')}")
        return f"{ESCALATION_HEAD}{token}. Причина: {'; '.join(auto)}.", auto
    missing = [r for r in auto if r not in line]
    if missing:
        line = (line[:-1] if line.endswith(".") else line) + "; " + "; ".join(missing) + "."
    return line, auto


def widened(run):
    """Why a quick run checks as many requirement hypotheses as deep does, or None when it does not (ADR-070)."""
    specs = run.run.get("spec_packages")
    if not specs or not trigger_counted(run) or (run.run.get("prev") or {}).get("explicit"):
        return None
    line, _ = escalation(run)
    if not line:
        return None
    reasons = line.partition("Причина:")[2].strip().rstrip(".")
    return f"spec {', '.join(specs)}" + (f"; {reasons}" if reasons else "")


def hypothesis_cap(run):
    return WIDENED_CAP if widened(run) else HYPOTHESIS_CAP.get(run.mode)


def is_requirement(h):
    """Under the general ceiling: fixes are all checked, the second finder's and the seam's have ceilings of their own."""
    return not h["fix"] and not is_cr(h) and not h["contract"]


def widened_line(run, hyps):
    why = widened(run)
    if not why:
        return None
    required = [h for h in hyps if is_requirement(h)]
    checked = sum(1 for h in required if h["verdict"] != "UNCHECKED")
    return f"{WIDENED_LINE} лимит расширен до {WIDENED_CAP} ({why}) — проверено {checked} из {len(required)}"


def code_review_guard(run, records):
    """The trigger of SKILL.md Step 2, enforced at render: only for runs whose skill text knows the role."""
    if run.mode != "quick" or not run.run.get("code_review_contract"):
        return []
    rec = records.get(CR_ROLE)
    line, auto = escalation(run)
    explicit = (run.run.get("prev") or {}).get("explicit")
    if rec is None:
        return [f"эскалация сработала, а записи роли {CR_ROLE} нет — запишите dispatched, skipped или failed"] if line else []
    status = rec.get("status")
    if status == "skipped":
        if not trigger_counted(run):
            return []
        reason = str(rec.get("reason", "")).strip()
        if reason == CR_SKIP_PREV:
            return [] if explicit else [f"роль {CR_ROLE} пропущена как «{CR_SKIP_PREV}», а prev не передан явно — "
                                        f"запиши причину по фактам прогона"]
        if not line:
            return []
        why = "; ".join(auto) or "строка эскалации в decisions.json"
        return [f"роль {CR_ROLE} пропущена («{reason}»), а эскалация сработала ({why}) — "
                f"запусти /code-review high <target> и запиши dispatched"]
    if status != "dispatched":
        return []
    errors = []
    if not line:
        errors.append(f"роль {CR_ROLE} запущена без триггера эскалации")
    if explicit:
        errors.append(f"роль {CR_ROLE} запущена в повторном прогоне с явным prev")
    return errors


def cmd_check(a):
    run = Run(a.report)
    errors, _ = check_run(run)
    if errors:
        fail(EXIT_CONTRACT, "; ".join(errors))
    print(json.dumps({"ok": True}))


# ---------------------------------------------------------------- hypotheses

def norm_severity(value):
    """Agents write `medium` as often as `Medium`; orchestrate-plan R2 reads the cell case-sensitively."""
    s = str(value or "").strip().capitalize()
    s = SEVERITY_ALIASES.get(s.lower(), s)
    return s if s in SEVERITIES else value


def evidence_paths(text):
    return list(dict.fromkeys(SITE_RE.findall(text or "")))


class Paths:
    """Agents cite paths as they please — absolute, bare, relative; reports and test roots speak repo-relative."""

    def __init__(self):
        self.top = Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve()
        self._files = None

    def rel(self, p):
        if p.startswith("/"):
            try:
                return Path(p).resolve().relative_to(self.top).as_posix()
            except ValueError:
                return p
        return p[2:] if p.startswith("./") else p

    def site(self, s):
        m = re.match(r"^(.*?)(:\d[\d-]*)?$", s)
        return self.rel(m.group(1)) + (m.group(2) or "")

    def exists(self, p):
        return not p.startswith("/") and (self.top / p).is_file()

    def files(self):
        if self._files is None:
            # -z keeps non-ASCII names unquoted; an unmerged path is listed once per stage, so dedupe.
            out = git("-C", str(self.top), "ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout
            self._files = list(dict.fromkeys(f for f in out.split("\0") if f))
        return self._files


def root_pattern(root):
    """A root is a test directory or a co-located test file glob (`src/**/*.test.ts`), so it matches itself and
    anything below it. `**` spans directories, `*` stays inside one segment, everything else is literal — `[id]` is
    a directory name."""
    segs = posixpath.normpath(root).split("/")
    parts = ["(?:[^/]+/)*" if seg == "**" else "[^/]*".join(map(re.escape, seg.split("*"))) + "/" for seg in segs]
    if segs[-1] == "**":
        return "".join(parts) + ".+"
    return "".join(parts)[:-1] + "(?:/.+)?"


def under_root(path, roots):
    # Built by hand rather than PurePosixPath.full_match: render must keep running below Python 3.13.
    n = posixpath.normpath(path)
    if n == ".." or n.startswith(("../", "/")):
        return False
    return any(re.fullmatch(root_pattern(r), n) for r in roots)


def test_citation(evidence, roots, paths):
    """(accepted, note): a cited path under a test root, or one that resolves to exactly one file under them."""
    misses = []
    for raw in evidence_paths(evidence):
        p = paths.rel(raw)
        if under_root(p, roots):
            return True, None
        if p.startswith("/") or paths.exists(p):
            continue
        hits = [f for f in paths.files() if (f == p or f.endswith("/" + p)) and under_root(f, roots)]
        if len(hits) == 1:
            return True, f"путь восстановлен: `{raw}` → `{hits[0]}`"
        misses.append(f"`{raw}`: совпадений под test roots — {len(hits)}")
    return False, "; ".join(misses) or None


def no_runtime(h, v):
    """Both keys: the reader names the artifact, the checker agrees independently; never for security."""
    return (h.get("runtime") is False and bool(str(h.get("artifact") or "").strip())
            and (v or {}).get("runtime") is False and not h.get("security"))


def git_text(top, *args):
    """git's output, or None when git fails; bytes are decoded leniently, a non-UTF-8 blob must not stop render."""
    try:
        proc = subprocess.run(["git", "-C", str(top), *args], capture_output=True)
    except OSError:
        return None
    return proc.stdout.decode("utf-8", errors="replace") if proc.returncode == 0 else None


def author_decision(h, v, paths):
    """(closed, note): the third key of a security fix with no runtime path is a human's decision found in HEAD
    (ADR-057). None for the note when the hypothesis is not such a fix or names no decision."""
    v = v or {}
    raw = h.get("decided")
    if not (h.get("fix") and h.get("security") and h.get("runtime") is False and str(h.get("artifact") or "").strip()
            and v.get("runtime") is False and isinstance(raw, str)):
        return False, None
    m = DECIDED_RE.match(raw.strip())
    if not m:
        return False, f"решение `{raw}` не в формате path:line"
    path = posixpath.normpath(paths.rel(m.group("path")))
    line = int(m.group("line"))
    site = f"{path}:{line}"
    outside = (False, f"решение `{site}` вне docs/adr/ и specs/")
    missing = (False, f"решение `{site}` не в HEAD")
    if path.startswith(("/", "../")) or not path.startswith(DECISION_CARRIERS):
        return outside
    pathspec = f":(literal){path}"
    tree = git_text(paths.top, "--no-optional-locks", "ls-tree", "HEAD", "--", pathspec)
    if not (tree or "").strip():
        return missing
    if tree.split()[0] not in ("100644", "100755"):
        return False, f"решение `{site}` вне docs/adr/ и specs/ (не обычный файл)"
    status = git_text(paths.top, "--no-optional-locks", "status", "--porcelain", "--", pathspec)
    if status is None:
        return missing
    if status.strip():
        return False, f"решение `{site}` не закоммичено: файл изменён в рабочем дереве"
    blob = git_text(paths.top, "cat-file", "-p", f"HEAD:{path}")
    if blob is None:
        return missing
    lines = blob.count("\n") + (1 if blob and not blob.endswith("\n") else 0)
    if line > lines:
        return False, f"решение `{site}` за концом файла: в HEAD {lines} строк"
    blame = git_text(paths.top, "blame", "--porcelain", "-L", f"{line},{line}", "HEAD", "--", path)
    if not (blame or "").strip():
        return missing
    sha = blame.split(None, 1)[0][:7]
    subject = next((l[len("summary "):] for l in blame.splitlines() if l.startswith("summary ")), "")
    # A loop that may edit any file a finding names must not be able to write the human's key itself.
    if FIX_COMMIT_RE.search(subject) or PLAN_MARKER in subject:
        return False, f"решение `{site}` записал цикл исправлений: commit {sha} «{subject}»"
    if v.get("decision_confirmed") is not True:
        return False, f"checker не подтвердил решение `{site}`"
    return True, f"{DECISION_CLOSED}: `{site}` (reader + checker, есть в HEAD)"


def close_clean(evidence, h, roots, paths):
    """The one bar a CLEAN meets, whether the checker or a refuting skeptic supplied the evidence."""
    if not evidence_paths(evidence):
        return "INCONCLUSIVE", ["CLEAN без цитаты `file:line` понижен"]
    if not h["fix"]:
        return "CLEAN", []
    if h["no_runtime"]:
        return "CLEAN", [f"без пути исполнения: {h['artifact']} (reader + checker)"]
    if h.get("author_closed"):
        return "CLEAN", [h["decision_note"]]
    ok, note = test_citation(evidence, roots, paths)
    notes = [note] if note else []
    if not ok:
        # The refusal reason is printed only where the row stays: a test citation needs no decision.
        decision = [h["decision_note"]] if h.get("decision_note") else []
        return "INCONCLUSIVE", notes + decision + ["CLEAN по исправлению без цитаты теста понижен"]
    return "CLEAN", notes


def security_floor(severity):
    """R2 stops for a human only on a Critical/High [security] row; an unknown grade is left for its own refusal."""
    return "High" if severity in SEVERITIES and severity not in CH else severity


def is_cr(h):
    return h.get("source", "").startswith(CR_SOURCE)


def is_adr(h):
    return h.get("source", "").startswith("adr:")


def excused(run):
    """How many hypotheses lost checkers could hold: each is a named hole in the coverage, not a reason to lose the report."""
    return CHECKER_LOAD * sum(1 for r in run.dec.get("roles", []) if r.get("role") == "checker"
                              for d in r.get("dispatches", []) if d.get("returned") is False)


def is_contract(h):
    return h.get("source", "").startswith(load_contract_module().CONTRACT_SOURCE)


def close_contract_clean(evidence, h, roots, paths, seam):
    """A seam CLEAN closes on a sibling citation counted at the recorded sha, or on a site of our own."""
    cs = load_contract_module()
    sites = cs.sibling_sites(evidence, seam)
    bad = [s["note"] for s in sites if not s["ok"]]
    if any(s["ok"] for s in sites):
        return "CLEAN", bad
    verdict, notes = close_clean(cs.strip_sibling_sites(evidence), h, roots, paths)
    return verdict, bad + notes


def sibling_block(row, hid, evidence, seam, errors):
    """The «Для соседнего репо» entry of a BROKEN whose fix lies in the sibling, or None after recording why not."""
    cs = load_contract_module()
    missing = [k for k in ("issue", "fix", "conditions") if not str(row.get(k) or "").strip()]
    if missing:
        errors.append(f"{hid}: у блока соседа нет полей {', '.join(missing)} (finding checker)")
    text = " ".join(str(s) for s in row.get("sites") or []) + " " + (evidence or "")
    ok = list(dict.fromkeys(s["site"] for s in cs.sibling_sites(text, seam) if s["ok"]))
    if not ok:
        errors.append(f"{hid}: у блока соседа нет засчитанной цитаты соседа (finding.sites или evidence checker)")
    if missing or not ok:
        return None
    return dict(row, sibling_sites=ok)


def code_review_fates(run):
    """Every item of the second finder ends up exactly once: merged into a reader candidate or as a hypothesis."""
    if not run.by_role(CR_ROLE):
        return []
    errors = []
    seen = set()
    for h in run.hypotheses():
        if h.get("id") in seen:
            errors.append(f"гипотеза {h.get('id')} записана дважды: id второго finder'а продолжают нумерацию reader'а")
        seen.add(h.get("id"))
    merged =[m for d in run.dec.get("dedupe", []) for m in d.get("merged", [])]
    for stem, env in run.by_role(CR_ROLE):
        sources = [h.get("source", "") for h in env.get("hypotheses", [])]
        for item in env.get("items", []):
            fid = f"{stem}:{item.get('id')}"
            fates = merged.count(fid) + sources.count(f"{CR_SOURCE}{item.get('id')}")
            if fates != 1:
                errors.append(f"у находки {fid} {'нет судьбы' if fates == 0 else f'{fates} судьбы'}: "
                              f"слить через dedupe или сделать гипотезой {CR_SOURCE}{item.get('id')}")
    return errors


def escalation_text(run, records):
    line, _ = escalation(run)
    if line is None:
        return None
    dispatched = (records.get(CR_ROLE) or {}).get("status") == "dispatched"
    return line + (CR_ESCALATION_SUFFIX if dispatched else "")


def code_review_line(run, records, hyps):
    """The receipt's and the coverage's account of the second finder; None when the run never considered it."""
    rec = records.get(CR_ROLE)
    if rec is None:
        return None
    status = rec.get("status")
    if status == "skipped":
        return f"{CR_LINE} /code-review — пропущен ({rec.get('reason')})"
    if status == "failed":
        return f"{CR_LINE} /code-review — не отработал ({rec.get('reason')})"
    items = [i for _, env in run.by_role(CR_ROLE) for i in env.get("items", [])]
    level = next((env.get("level") for _, env in run.by_role(CR_ROLE) if env.get("level")), "high")
    stems = {s for s, _ in run.by_role(CR_ROLE)}
    merged = sum(1 for d in run.dec.get("dedupe", []) for m in d.get("merged", []) if m.split(":")[0] in stems)
    cr = [h for h in hyps if is_cr(h)]
    checked = sum(1 for h in cr if h["verdict"] != "UNCHECKED")
    unchecked = len(cr) - checked
    # Only what lies past the ceiling is the ceiling's doing; the rest is a checker that returned no verdict.
    capped = min(unchecked, max(0, len(cr) - CR_HYPOTHESIS_CAP))
    missed = unchecked - capped
    tail = (f", {capped} не проверено (лимит {CR_HYPOTHESIS_CAP})" if capped else "") + \
           (f", {missed} не проверено (нет вердикта checker)" if missed else "")
    return f"{CR_LINE} /code-review {level} — {len(items)} находок: {merged} слито с reader, {checked} проверено{tail}"


def contract_line(run, hyps, table, sibling):
    """The receipt's and the coverage's account of the seam; None when nothing was declared or the diff missed the surface."""
    seam = run.run.get("contract")
    if not seam:
        return None
    if not seam.get("checked"):
        return f"{CONTRACT_LINE} не проверен — {seam.get('reason')}"
    if not seam.get("active"):
        return None
    ref, sib = seam["ref"], seam["sibling"]
    seam_mod = load_contract_module()
    rule = str(ref.get("rule", ""))
    kind, _, note = rule.partition(": ")
    how = {seam_mod.RULE_BRANCH: "одноимённая ветка", seam_mod.RULE_TICKET: "по ключу тикета",
           seam_mod.RULE_BASE: f"база этого diff: {note}"}.get(kind, f"ветка интеграции: {note}")
    n = sum(1 for h in hyps if h.get("contract"))
    if n:
        here = sum(1 for r in table if r.get("contract"))
        sec = " [security]" if any(r.get("security") for r in sibling) else ""
        tail = f"гипотез {n}, BROKEN здесь {here}, у соседа {len(sibling)}{sec}"
    else:
        tail = "гипотез 0"
    dirty = seam.get("dirty_paths") or []
    if dirty:
        tail += f"; у соседа незакоммиченные правки: {len(dirty)} файлов"
    return f"{CONTRACT_LINE} {sib['name']} @ {ref['name']} ({str(ref['sha'])[:7]}, {ref['date']}) — {how}; {tail}"


def verdict_errors(run):
    """A verdict word outside the role's set is refused, never read as UNCHECKED: that would invent a row."""
    errors = []
    for role, allowed in VERDICTS.items():
        for key, v in run.verdicts(role).items():
            if v["verdict"] not in allowed:
                errors.append(f"{key}: вердикт {role} {v['raw_verdict']!r} вне {'/'.join(allowed)}")
    return errors


def resolve_hypotheses(run, skeptic, paths):
    """Apply references/hypotheses.md §Verdict transitions. Returns (hypotheses, table rows, sibling blocks, errors)."""
    checker = run.verdicts("checker")
    roots = run.test_roots()
    cap = hypothesis_cap(run)
    seam = run.run.get("contract")
    rows, sibling, errors, out = [], [], [], []
    for h in run.hypotheses():
        h = dict(h)
        hid = h.get("id")
        h["fix"] = h.get("source", "").split(":")[0] in FIX_SOURCES or bool(h.get("fix"))
        h["contract"] = is_contract(h)
        if h["contract"] and not (seam or {}).get("active"):
            errors.append(f"{hid}: гипотеза шва при неактивном шве (run.json → contract)")
        v = checker.get(hid)
        h["no_runtime"] = no_runtime(h, v)
        h["author_closed"], h["decision_note"] = author_decision(h, v, paths)
        verdict = (v or {}).get("verdict", "UNCHECKED")
        evidence = (v or {}).get("evidence", "")
        notes = []
        if verdict == "CLEAN":
            if h["contract"]:
                verdict, notes = close_contract_clean(evidence, h, roots, paths, seam)
            else:
                verdict, notes = close_clean(evidence, h, roots, paths)
        h.update(verdict=verdict, evidence=evidence, notes=notes,
                 confidence=(v or {}).get("confidence"), skeptic=None, disputed=False, refuted_clean=False)

        if verdict == "BROKEN":
            sk = skeptic.get(hid)
            if sk is None:
                errors.append(f"BROKEN по {hid} не прошёл скептика")
            else:
                h["skeptic"] = sk.get("verdict")
                h["skeptic_evidence"] = sk.get("evidence", "")
                if sk.get("verdict") == "REFUTED":
                    if h.get("security"):
                        h["disputed"] = True
                    elif h["fix"]:
                        h["verdict"], more = close_clean(h["skeptic_evidence"], h, roots, paths)
                        h["refuted_clean"] = h["verdict"] == "CLEAN"
                        h["notes"] += more + ["CLEAN по опровержению скептика" if h["refuted_clean"] else "BROKEN опровергнут скептиком"]
                    else:
                        h["verdict"] = "INCONCLUSIVE"
                        h["notes"].append("BROKEN опровергнут скептиком")
            # techdebt: docs/techdebt/2026-09-26-review2-hypothesis-row-dedupe.md
            if h["verdict"] == "BROKEN":
                f = (v or {}).get("finding")
                if not f:
                    errors.append(f"BROKEN по {hid} без finding")
                else:
                    row = dict(f)
                    row.update(id=hid, role=f"hypothesis:{hid}", security=bool(h.get("security")) or f.get("security", False),
                               severity=(sk or {}).get("severity") or f.get("severity") or v.get("severity") or "High",
                               confidence=v.get("confidence"), skeptic=h["skeptic"],
                               skeptic_evidence=h.get("skeptic_evidence", ""), disposition="table",
                               disputed=h["disputed"], hypothesis=True)
                    row["severity"] = norm_severity(row["severity"])
                    if row["severity"] not in SEVERITIES:
                        errors.append(f"BROKEN по {hid}: неизвестная severity {row['severity']!r}")
                    if h["fix"]:
                        row["fix_broken"] = True
                        # R3 and /review-fix demand a path test only on [semantics] or [fix-unconfirmed].
                        if not h["no_runtime"]:
                            row["semantics"] = True
                            if not row.get("recheck") and h.get("recheck"):
                                row["recheck"] = h["recheck"]
                    if row["security"]:
                        row["severity"] = security_floor(row["severity"])
                    if not h["contract"]:
                        rows.append(row)
                    else:
                        side = str(f.get("fix_side") or "").strip().lower()
                        if side not in load_contract_module().SIDES:
                            errors.append(f"{hid}: fix_side {f.get('fix_side')!r} вне here/sibling/unknown (finding checker)")
                        elif side == "here":
                            row["contract"] = True
                            rows.append(row)
                        else:
                            # Outside the table: the fix loop of this repo cannot close a fix that lies in the sibling.
                            block = sibling_block(dict(row, side=side), hid, evidence, seam, errors)
                            if block:
                                sibling.append(block)
        # Without a runtime path there is no test to write, so an undecided one is coverage, not a row.
        if h["fix"] and h["verdict"] in ("INCONCLUSIVE", "UNCHECKED") and not (h["no_runtime"] and h["verdict"] == "INCONCLUSIVE"):
            recheck = h.get("recheck") or "путь исполнения из гипотезы " + str(hid)
            rows.append({
                "id": hid, "role": f"hypothesis:{hid}", "severity": "High", "hypothesis": True,
                "fix_unconfirmed": True, "security": bool(h.get("security")), "semantics": True,
                "sites": h.get("start_files", [])[:1] or ["—"],
                "issue": f"{FIX_UNCONFIRMED_ISSUE} {recheck}",
                "fix": f"regression-тест через {recheck}",
                "conditions": f"дефект из источника `{h.get('source')}` мог остаться после исправления",
                # The checker's evidence is printed once, in «Гипотезы»; a copy here doubled the report.
                "why_tests_miss": "нет теста, который проходит путь исполнения"
                                  + (f"; проверка — в «{SEC_HYPOTHESES}», {hid}" if evidence else ""),
                "recheck": recheck, "confidence": h.get("confidence"), "skeptic": None,
                "disposition": "table",
            })
        out.append(h)

    cr_checked = [h for h in out if is_cr(h) and h["verdict"] != "UNCHECKED"]
    if len(cr_checked) > CR_HYPOTHESIS_CAP:
        errors.append(f"проверено {len(cr_checked)} гипотез {CR_ROLE} при лимите {CR_HYPOTHESIS_CAP}")
    seam_cap = load_contract_module().CONTRACT_HYPOTHESIS_CAP.get(run.mode)
    seam_checked = [h for h in out if h["contract"] and h["verdict"] != "UNCHECKED"]
    if seam_cap is not None and len(seam_checked) > seam_cap:
        errors.append(f"проверено {len(seam_checked)} гипотез шва при лимите {seam_cap}")
    if cap is not None:
        required = [h for h in out if is_requirement(h)]
        non_fix = [h for h in required if h["verdict"] != "UNCHECKED"]
        if len(non_fix) > cap:
            errors.append(f"проверено {len(non_fix)} гипотез при лимите {cap}")
        # references/hypotheses.md §Limits: a marked corpus must not crowd out the spec's invariants.
        adr = [h for h in non_fix if is_adr(h)]
        if len(adr) > cap // 2:
            errors.append(f"проверено {len(adr)} ADR-гипотез при доле {cap // 2}")
        if isinstance(run.run.get("spec_packages"), list):
            adrs = sum(1 for h in required if is_adr(h))
            # The sum only: under a full limit an unmet ADR share could be refused but not repaired (ADR-070).
            owed = min(cap, min(adrs, cap // 2) + len(required) - adrs)
            if len(non_fix) + excused(run) < owed:
                errors.append(f"проверено {len(non_fix)} гипотез требований из {owed}, которые помещаются в лимит {cap} — "
                              f"отправь остальные checker; не ответившего дважды запиши с returned: false")
    return out, rows, sibling, errors


# ---------------------------------------------------------------- findings

def as_confidence(value):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def under_bar(mode, severity, confidence):
    """No number, no bar: a skeptic's own finding carries no confidence, and quick has no thresholds."""
    conf = as_confidence(confidence)
    return mode in THRESHOLDS and severity in SEVERITIES and conf is not None and conf < THRESHOLDS[mode][severity]


def apply_threshold(mode, f, fate, errors):
    """The fate after the confidence table: render sets `below_threshold`, and refuses a fate that contradicts the table."""
    if mode not in THRESHOLDS or f["severity"] not in SEVERITIES:
        return fate
    raw = f.get("confidence")
    if raw is not None and as_confidence(raw) is None:
        errors.append(f"{f['id']}: confidence {raw!r} не число")
        return fate
    cut = under_bar(mode, f["severity"], raw)
    if cut and fate is None and f["skeptic"] != "REFUTED":
        return "below_threshold"
    if cut and fate == "table":
        errors.append(f"{f['id']}: confidence {raw} ниже порога {f['severity']} — убери судьбу, render срежет находку сам")
    if not cut and fate == "below_threshold":
        why = ("без confidence порог не применяется" if raw is None else
               f"confidence {raw} не ниже порога {f['severity']}")
        errors.append(f"{f['id']}: судьба below_threshold, но {why}")
    return fate


def resolve_findings(run, skeptic, errors):
    dedupe = {}
    for d in run.dec.get("dedupe", []):
        for m in d.get("merged", []):
            dedupe[m] = d.get("keep")
    disp = run.dec.get("dispositions", {})
    sev_over = run.dec.get("severity", {})
    flags = run.dec.get("flags", {})
    out = []
    found = run.findings()
    confidence = {f["id"]: f.get("confidence") for f in found}
    for f in found:
        fid = f["id"]
        if fid in dedupe:
            continue
        f["merged_from"] = [m for m, k in dedupe.items() if k == fid]
        authored = norm_severity(f.get("severity"))
        f["severity"] = norm_severity(sev_over.get(fid, f.get("severity")))
        if f["severity"] not in SEVERITIES:
            errors.append(f"{fid}: неизвестная severity {f['severity']!r}")
        for flag in flags.get(fid, []):
            f[flag.replace("-", "_")] = True
        sk = skeptic.get(fid)
        f["skeptic"] = sk.get("verdict") if sk else None
        f["skeptic_evidence"] = sk.get("evidence", "") if sk else ""
        if sk and sk.get("severity"):
            regrade = norm_severity(sk["severity"])
            if regrade not in SEVERITIES:
                errors.append(f"{fid}: неизвестная severity скептика {sk['severity']!r}")
            elif regrade != f["severity"]:
                f["regraded_from"], f["severity"] = f["severity"], regrade
        # Before the confidence threshold: a lowered grade would otherwise drop the row below its bar instead.
        if f.get("security") and authored in CH:
            f["severity"] = security_floor(f["severity"])
        numbered = run.mode in THRESHOLDS and as_confidence(f.get("confidence")) is not None
        if numbered:
            # Two agents who report one defect must not lose it to the lower number of the copy that was kept.
            copies = [as_confidence(confidence.get(m)) for m in f["merged_from"]]
            f["confidence"] = max([as_confidence(f["confidence"])] + [c for c in copies if c is not None])
            if f["skeptic"] == "UNVERIFIABLE":
                f["confidence"] = min(f["confidence"], UNVERIFIABLE_CAP)

        d = apply_threshold(run.mode, f, disp.get(fid), errors)
        # After the bar: the author's silence neither drops a finding nor rescues one, it only lowers the number shown.
        if numbered and f.get("unconfirmed_by_author") and f["severity"] in CH:
            f["confidence"] = min(f["confidence"], UNCONFIRMED_CAP)
        if d is None:
            errors.append(f"у кандидата {fid} нет судьбы")
        elif isinstance(d, list):
            errors.append(f"у кандидата {fid} больше одной судьбы")
        elif d not in DISPOSITIONS:
            errors.append(f"у кандидата {fid} неизвестная судьба {d!r}")
        f["disposition"] = d
        if d == "eliminated_by_author" and f.get("unconfirmed_by_author"):
            errors.append(f"{fid}: автор не ответил на вопрос, а судьба eliminated_by_author — это его ответ")
        if f["skeptic"] == "REFUTED" and d != "not_a_problem":
            errors.append(f"{fid} опровергнут скептиком, но судьба {d!r}, а не not_a_problem")
        # A skeptic's own finding already came out of the adversarial pass; a second skeptic on it is not asked for.
        if d == "table" and f["severity"] in CH and f["skeptic"] is None and f["role"] != "skeptic":
            errors.append(f"{fid}: {f['severity']} в таблице без скептика")
        out.append(f)
    for fid in disp:
        if not any(f["id"] == fid for f in out) and fid not in dedupe:
            errors.append(f"судьба задана для неизвестного кандидата {fid}")
    return out


def require_three_fields(rows, errors):
    for r in rows:
        if r["severity"] in CH:
            missing = [k for k in ("conditions", "why_tests_miss", "recheck") if not str(r.get(k, "")).strip()]
            if missing:
                errors.append(f"{r['id']}: у {r['severity']} нет полей {', '.join(missing)}")


def tags(r):
    t = {
        "security": r.get("security"), "contract": r.get("contract"),
        "semantics": r.get("semantics"), "disputed": r.get("disputed"),
        "fix-unconfirmed": r.get("fix_unconfirmed"), "fix-broken": r.get("fix_broken"),
        "verified": r.get("skeptic") == "CONFIRMED",
        "unverified": r.get("skeptic") == "UNVERIFIABLE", "clarified": r.get("clarified"),
    }
    return " ".join(f"[{k}]" for k in TAG_ORDER if t[k])


def depth(r):
    return "прочитано + скептик" if r.get("skeptic") == "CONFIRMED" else "прочитано"


# ---------------------------------------------------------------- render

def cell(text):
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ").strip()


def site(r):
    sites = r.get("sites") or ([f"{r['file']}:{r['line']}"] if r.get("file") else [])
    if not sites and r.get("file"):
        sites = [r["file"]]
    return sites


def agent_label(r):
    return r.get("agent") or r.get("role", "")


def opening(text):
    """A bold label ends a sentence; render's own literals start lowercase because they also follow tags in the Issue cell."""
    s = str(text if text is not None else "")
    return s[:1].upper() + s[1:]


def refuted_hypotheses(hyps):
    """A refuted hypothesis lands in «Гипотезы» («Спорные»), never in «Что здесь НЕ проблема»."""
    return [h for h in hyps if h.get("skeptic") == "REFUTED"]


def also_code_review(r):
    """Deep's finder dedupe stays silent; only an item of the second finder leaves its mark on the row it joined."""
    ids = [m.split(":", 1)[1] for m in r.get("merged_from", []) if Run.role_of(m.split(":", 1)[0]) == CR_ROLE]
    return f"(также: code-review {', '.join(ids)})" if ids else ""


def fix_text(r):
    """«Как перепроверить» is printed for Critical/High only; a lower [semantics] row carries its path in Fix."""
    fix = r.get("fix") or ""
    if r.get("semantics") and r["severity"] not in CH and r.get("recheck"):
        return f"{fix} Тест проходит путь: `{r['recheck']}`".strip()
    return fix


def sibling_lines(seam, sibling):
    """«Для соседнего репо»: one header line, then the two groups, numbered across both (contracts/report-and-receipt.md)."""
    ref = seam.get("ref") or {}
    sib = seam.get("sibling") or {}
    lines = [f"Сосед: `{sib.get('name')}` @ `{ref.get('name')}` (`{str(ref.get('sha', ''))[:7]}`, {ref.get('date')})"
             f" — клон `{sib.get('clone')}`", ""]
    n = 0
    for side, title in (("sibling", SIB_FIX), ("unknown", SIB_UNKNOWN)):
        group = [r for r in sibling if r["side"] == side]
        if not group:
            continue
        lines += [f"### {title}", ""]
        for r in group:
            n += 1
            labels = " ".join(t for t, on in (("[security]", r.get("security")), ("[disputed]", r.get("disputed"))) if on)
            lines += [f"{n}. **{opening(r.get('issue'))}** — {', '.join(f'`{s}`' for s in r['sibling_sites'])}",
                      "   " + " · ".join(x for x in (labels, r["severity"], str(r["id"])) if x),
                      f"   Что ломается: {opening(r.get('conditions'))}",
                      f"   Правка: {opening(r.get('fix'))}", ""]
    return lines[:-1]


def pre_existing_lines(entries, dropped):
    if not entries:
        return []
    lines = ["Встречены по пути, скептик их не проверял. Не находки этого review: в таблицу, счёт и цикл исправлений не входят.", ""]
    for e in entries:
        why = f" Почему серьёзно: {e['why'].rstrip('.')}." if e["why"] else ""
        lines.append(f"- {'`' + e['site'] + '`' if e['site'] else 'место не названо'} — {opening(e['issue']).rstrip('.')}.{why}")
    if dropped:
        lines.append(f"- Ещё {dropped} сверх {PRE_EXISTING_CAP} на агента не показаны.")
    return lines


def render_markdown(run, table, hyps, not_problem, errors_free_counts, records, sibling=(), cut=(), old=((), 0)):
    mode, dec, runrec = run.mode, run.dec, run.run
    prim = run.primary()
    L = []
    title = dec.get("title") or Path(runrec["report_path"]).stem.split("-review2-")[-1]
    sha = runrec["head_sha"]
    dirty = " + незакоммиченные изменения" if runrec.get("dirty") else ""
    L += [f"# Review2 — {title}", "", f"Состояние на коммите `{sha[:10]}`{dirty}",
          f"Scope: {dec.get('scope_line') or runrec['scope']['kind']}",
          f"Mode: /review2 {mode}", f"Date: {runrec['date']}", ""]

    def section(name, lines):
        if lines:
            L.extend([f"## {name}", "", *lines, ""])

    section(SEC_IMPLEMENTED, [f"- {x}" for x in dec.get("implemented") or prim.get("implemented", [])])
    section(SEC_GOOD, [f"- {x}" for x in dec.get("good") or prim.get("good", [])])

    crit = [r for r in table if r["severity"] in CH]
    lines = []
    for r in crit:
        lines += [f"**{r['n']}. {opening(r.get('issue'))}** — {', '.join(f'`{s}`' for s in site(r))}", "",
                  f"{tags(r)} · {r['severity']} · {agent_label(r)} · глубина: {depth(r)}".strip(" ·"), ""]
        lines += [f"**Условия.** {opening(r.get('conditions'))}", "",
                  f"**Почему не ловят тесты.** {opening(r.get('why_tests_miss'))}", "",
                  f"**Как перепроверить.** `{r.get('recheck', '')}`", "",
                  f"**Исправление.** {opening(r.get('fix'))}", ""]
        if r.get("example"):
            lines += ["```", r["example"], "```", ""]
        if r.get("skeptic_evidence") and r.get("skeptic") in ("CONFIRMED", "REFUTED", "UNVERIFIABLE"):
            lines += [f"Скептик ({r['skeptic']}): {r['skeptic_evidence']}", ""]
    section(SEC_CRITICAL, lines)

    role_sections = {n: s["section"] for n, s in run.roles["roles"].items() if s.get("section")}
    ml = [r for r in table if r["severity"] not in CH]
    general = [r for r in ml if r.get("role") not in role_sections]
    section(SEC_IMPROVEMENTS, [f"{r['n']}. **{r.get('issue', '')}** — {', '.join(f'`{s}`' for s in site(r))}  \n"
                               f"   {fix_text(r)}" for r in general])

    if sibling:
        section(SEC_SIBLING, sibling_lines(runrec.get("contract") or {}, sibling))

    if hyps:
        lines = ["| Гипотеза | Источник | Вердикт | Чем закрыта |", "|---|---|---|---|"]
        for h in hyps:
            src = h.get("source", "")
            if not h.get("agreed", False) and not h["fix"]:
                src += " · выведена, не согласована"
            verdict = f"{VERDICT_ICON.get(h['verdict'], '')} {h['verdict']}".strip() + (" (спорная)" if h.get("disputed") else "")
            closed = (h.get("skeptic_evidence") if h.get("refuted_clean") else h.get("evidence")) or "—"
            if h["notes"]:
                closed += " · " + "; ".join(h["notes"])
            lines.append(f"| {cell(h.get('id'))}: {cell(h.get('statement'))} | {cell(src)} | {cell(verdict)} | {cell(closed)} |")
        disputed = [h for h in hyps if h.get("skeptic") == "REFUTED"]
        if disputed:
            lines += ["", "Спорные — проверяющий и скептик разошлись:", ""]
            for h in disputed:
                lines.append(f"- **{h['id']}** — проверяющий: {h.get('evidence', '')}; скептик: {h.get('skeptic_evidence', '')}")
        section(SEC_HYPOTHESES, lines)

    knowledge, drift = [], []
    for k in run.list_from_all("knowledge"):
        (drift if str(k.get("item", "")).startswith("7c") else knowledge).append(k)
    drift += run.list_from_all("drift")
    section(SEC_KNOWLEDGE, [f"- **{k.get('what', k.get('item', ''))}** → `{k.get('home', '')}`\n"
                            f"  «{k.get('sentence', '')}»\n  Grep: в docs не найдено — `{k.get('grep', '')}`."
                            for k in knowledge[:3]])
    section(SEC_DRIFT, [f"- `{d.get('doc', d.get('file', ''))}` — {d.get('says', '')} → {d.get('must_say', '')}\n"
                        f"  Форма: {d.get('form', '')}. Причина: {d.get('cause', '')}." for d in drift]
            + affects_drift_lines(runrec))

    if mode == "final":
        section(SEC_CONTRACT_LINE, [dec.get("contract_line", "Не зафиксирован — см. Знания без дома")])
    for role, name in role_sections.items():
        if mode in run.roles["roles"][role]["modes"]:
            section(name, [f"{r['n']}. **{r.get('issue', '')}** — {', '.join(f'`{s}`' for s in site(r))}  \n"
                           f"   {fix_text(r)}" for r in ml if r.get("role") == role])
    if mode == "final":
        section(SEC_DEBATE, [f"- **{d.get('area', '')}** — F3: {d.get('f3', '')} · F4: {d.get('f4', '')}. "
                             f"Решает: {d.get('question', '')}" for d in dec.get("debate", [])])

    lines = [f"- **{f.get('issue', '')}** — {', '.join(f'`{s}`' for s in site(f))}"
             + (f"\n  Скептик: {f['skeptic_evidence']}" if f.get("skeptic_evidence") else "") for f in not_problem]
    lines += [f"- **{d.get('what', '')}** — {d.get('why', '')} ({d.get('ref', '')})" for d in dec.get("decisions", [])]
    section(SEC_NOT_A_PROBLEM, lines)

    section(SEC_EDGE, [f"{i + 1}. {x}" for i, x in enumerate(dec.get("edge_cases") or prim.get("edge_cases", []))])

    header = TABLE_QUICK if mode == "quick" else TABLE_FULL
    sep = "|---|------|-------|-------------|-----|" if mode == "quick" else "|---|------|-------|-------|------------|-------------|-----|"
    lines = [header, sep]
    for r in table:
        issue = " ".join(x for x in (tags(r), cell(r.get("issue")), "unconfirmed by author" if r.get("unconfirmed_by_author") else "",
                                     also_code_review(r)) if x)
        files = cell(", ".join(f"`{s}`" for s in site(r)))
        if mode == "quick":
            lines.append(f"| {r['n']} | {files} | {issue} | {r['severity']} | {cell(fix_text(r))} |")
        else:
            conf = r.get("confidence") if r.get("confidence") is not None else "—"
            lines.append(f"| {r['n']} | {files} | {issue} | {cell(agent_label(r))} | {conf} | {r['severity']} | {cell(fix_text(r))} |")
    section(SEC_SUMMARY, lines)

    section(SEC_COVERAGE, coverage_lines(run, records, hyps, table, not_problem, sibling, cut))
    section(SEC_PRE_EXISTING, pre_existing_lines(*old))

    counts = errors_free_counts
    # A plain hypothesis the skeptic refuted is in neither the table nor «Что здесь НЕ проблема».
    if any(r.get("skeptic") for r in table + not_problem + hyps):
        conf = sum(1 for r in table if r.get("skeptic") == "CONFIRMED")
        ref_findings = sum(1 for r in not_problem if r.get("skeptic") == "REFUTED")
        ref_hyps = len(refuted_hypotheses(hyps))
        unv = sum(1 for r in table if r.get("skeptic") == "UNVERIFIABLE")
        where = ([f"{ref_findings} — в «{SEC_NOT_A_PROBLEM}»"] if ref_findings else []) \
            + ([f"гипотезы: {ref_hyps} — в «{SEC_HYPOTHESES}»"] if ref_hyps else [])
        where = f" ({', '.join(where)})" if where else ""
        ver = f"Верификация: {conf} confirmed, {ref_findings + ref_hyps} refuted{where}, {unv} unverifiable."
    else:
        ver = "Верификация: не потребовалась (нет находок Critical/High)."
    regraded = sum(1 for r in table + not_problem if r.get("regraded_from"))
    if regraded:
        ver += f" Понижено в severity: {regraded}."
    from_refutation = sum(1 for r in table if r.get("role") == "skeptic")
    if from_refutation:
        ver += f" Из опровержения скептика: {from_refutation}."
    lines = [f"Coverage: {coverage_line(run)}", ver]
    esc = escalation_text(run, records)
    if esc:
        lines.append(esc)
    if dec.get("floor_line"):
        lines.append(dec["floor_line"])
    if mode == "final":
        lines.append("Все предложения с criticality≥High обоснованы текущим diff, не гипотетическим будущим. "
                     f"Отброшено как hypothetical-future: {counts.get('hypothetical_future', 0)} findings.")
    fates = " + ".join(f"{counts[d]} {d}" for d in DISPOSITIONS if counts.get(d))
    count = f"Счёт: {counts['raw']} кандидатов" + (f" = {fates}" if fates else "")
    # Hypothesis rows take no fate (report.md §decisions.json), so the candidate sum alone undercounts the table.
    from_hyps = sum(1 for r in table if r.get("hypothesis"))
    if from_hyps:
        count += f"; строк «{SEC_SUMMARY}»: {len(table)} = {counts['table']} table + {from_hyps} из гипотез"
    lines.append(count + ".")
    section(SEC_SANITY, lines)
    return "\n".join(L).rstrip() + "\n"


def short_claim(text, limit=80):
    """The claim up to its first sentence end past the opening words, else cut at a word."""
    s = " ".join(str(text or "").replace("**", "").split())
    end = next((m.start() + 1 for m in re.finditer(r"[.!?](?=\s|$)", s) if m.start() >= limit // 2), len(s))
    if end <= limit:
        return s[:end].rstrip(".")
    s = s[:limit].rsplit(" ", 1)[0]
    if s.count("`") % 2:
        s = s[:s.rindex("`")]
    return s.rstrip(" ,;:—(") + "…"


def cut_lines(cut):
    """What the confidence table kept out of the report, one line per file, the most serious file first."""
    def rank(f):
        return (not f.get("security"), SEVERITIES.index(f["severity"]), -as_confidence(f["confidence"]), f["id"])

    def grade(f):
        return ("[security] " if f.get("security") else "") + f["severity"]

    def item(f):
        line = f" :{f['line']}" if f.get("line") else ""
        skeptic = " (скептик: UNVERIFIABLE)" if f.get("skeptic") == "UNVERIFIABLE" else ""
        label = "[security] " if f.get("security") else ""
        return f"{label}**{f['severity']} {f['confidence']}**{line}{skeptic} — {short_claim(f.get('issue'))}"

    files = {}
    for f in sorted(cut, key=rank):
        files.setdefault(f.get("file") or "", []).append(f)
    lines = []
    for name, group in files.items():
        items = [item(f) for f in group[:CUT_SHOWN]]
        rest = [grade(f) for f in group[CUT_SHOWN:]]
        if rest:
            items.append(f"ещё {len(rest)}: " + ", ".join(f"{g} {rest.count(g)}" for g in dict.fromkeys(rest)))
        lines.append(f"  - {f'`{name}`' if name else 'без файла'}: " + " · ".join(items))
    return lines


def coverage_lines(run, records, hyps, table, not_problem, sibling=(), cut=()):
    L = []
    produced = {}
    for f in run.findings():
        produced.setdefault(f["role"], []).append(f["id"])
    refuted_ids = {f["id"] for f in not_problem if f.get("skeptic") == "REFUTED"}
    empty, refuted_all, skipped, uncovered = [], [], [], []
    for name, r in records.items():
        if r.get("status") == "skipped":
            files = r.get("files", [])
            skipped.append(f"`{name}` — {r.get('reason')}" + (f" (файлы: {', '.join(files)})" if files else ""))
            continue
        if r.get("status") == "failed":
            uncovered.append(f"`{name}` — не отработал: {r.get('reason')}")
            continue
        if name == CR_ROLE:
            continue  # its items are never candidates; the «Второй finder» bullet accounts for them
        for d in r.get("dispatches", []):
            if d.get("returned") is False:
                uncovered.append(f"`{name}` шард {d.get('shard', '?')}: агент не ответил — {', '.join(d.get('files', [])) or 'файлы не записаны'}")
        gaps = run.uncovered(name)
        uncovered += [f"`{name}` шард {n}: прочитано не всё — {', '.join(items)}" for n, items in gaps]
        if name in ("checker", "skeptic"):
            continue
        ids = produced.get(name, [])
        if not ids:
            # A role that skipped part of its files found nothing only in the rest: «Не покрыто» already names it.
            if not gaps:
                empty.append(f"`{name}`")
        elif set(ids) <= refuted_ids:
            refuted_all.append(f"`{name}` ({len(ids)})")
    L.append("- **Прозвонено и пусто:** " + (", ".join(empty) or "нет"))
    found = [", ".join(refuted_all)] if refuted_all else []
    refuted_h = refuted_hypotheses(hyps)
    if refuted_h:
        found.append("гипотезы " + ", ".join(str(h["id"]) for h in refuted_h))
    L.append("- **Нашли и опровергли:** " + ("; ".join(found) or "нет"))
    if run.mode in THRESHOLDS:
        L.append("- **Срезано порогом confidence:** " + (str(len(cut)) if cut else "нет"))
        L += cut_lines(cut)
    L.append("- **Не запускались:** " + ("; ".join(skipped) or "нет"))
    L.append("- **Не покрыто:** " + ("; ".join(uncovered) or "нет"))
    unchecked = [h["id"] for h in hyps if h["verdict"] == "UNCHECKED"]
    unchecked += [f"{h['id']} (без пути исполнения)" for h in hyps
                  if h["fix"] and h.get("no_runtime") and h["verdict"] == "INCONCLUSIVE"]
    L.append("- **Непроверенные гипотезы:** " + (", ".join(unchecked) or "нет"))
    src = sorted({h.get("source", "").split(":")[0] for h in hyps}) or ["нет гипотез"]
    L.append("- **Источники гипотез:** " + ", ".join(src))
    wide = widened_line(run, hyps)
    if wide:
        L.append(f"- **{WIDENED_LINE}** {wide[len(WIDENED_LINE):].strip()}")
    cr = code_review_line(run, records, hyps)
    if cr:
        floor = "; пол не применяется: встроенный скилл" if records[CR_ROLE].get("status") == "dispatched" else ""
        L.append(f"- **{CR_LINE[:-1]}:** {cr[len(CR_LINE):].strip()}{floor}")
    seam = contract_line(run, hyps, table, sibling)
    if seam:
        L.append(f"- **{CONTRACT_LINE[:-1]}:** {seam[len(CONTRACT_LINE):].strip()}")
    adr = adr_coverage(run.run, hyps)
    if adr:
        L.append(f"- **ADR по путям:** {adr}")
    prev = run.run.get("prev")
    if prev:
        anc = {True: "предок HEAD", False: "не предок HEAD — не использован", "unknown": "предок не проверен"}[prev.get("ancestor")]
        L.append(f"- **Прошлый отчёт:** `{prev['path']}` ({prev['format']}, {anc})")
    else:
        L.append("- **Прошлый отчёт:** нет")
    if run.run.get("dirty"):
        L.append("- Изменения рабочего дерева во время прогона не отслеживаются.")
    L.append(f"- {NOT_CONVERGED}")
    return L


def adr_coverage(runrec, hyps):
    """«N совпало, M проверено, K без Affects»; None where it would mislead — final builds no hypotheses,
    and a run without a path list selected nothing."""
    if runrec.get("mode") == "final":
        return None
    if runrec.get("adr_unavailable"):
        return f"не выполнен — {runrec['adr_unavailable']}"
    if runrec.get("adr_unmarked") is None:
        return None
    checked = sum(1 for h in hyps if is_adr(h) and h.get("verdict") != "UNCHECKED")
    line = f"{len(runrec.get('adr_seeds', []))} совпало, {checked} проверено, {runrec['adr_unmarked']} без Affects"
    # A broken Affects line drops its ADR out of selection; without this count it vanishes silently.
    errors = runrec.get("adr_errors") or []
    if errors:
        files = {e["file"] for e in errors}
        line += f", {len(files)} с ошибкой Affects: " + ", ".join(f"`{e['file']}:{e['line']}`" for e in errors)
    return line


def affects_drift_lines(runrec):
    return [f"- `{d['file']}:{d['line']}` — glob `{d['glob']}` больше ни с чем не совпадает "
            f"(diff удалил {', '.join(f'`{w}`' for w in d['was'])}) → исправить строку `Affects`"
            for d in runrec.get("affects_drift", [])]


def coverage_line(run):
    cov = run.dec.get("coverage_line") or run.primary().get("coverage", "")
    if TOOLING_LITERAL not in cov:
        cov = f"{cov.rstrip('. ')}; {TOOLING_LITERAL}".lstrip("; ")
    return cov


def gitignore_note(path):
    ignored = git("check-ignore", "-q", str(path), check=False).returncode == 0
    return "в .gitignore" if ignored else "ВНИМАНИЕ: файл попадёт в git"


def cmd_render(a):
    run = Run(a.report)
    errors, records = check_run(run)
    errors += verdict_errors(run)
    errors += code_review_fates(run)
    skeptic = run.verdicts("skeptic")
    paths = Paths()
    hyps, hyp_rows, sibling, h_err = resolve_hypotheses(run, skeptic, paths)
    errors += h_err
    findings = resolve_findings(run, skeptic, errors)
    table = [f for f in findings if f["disposition"] == "table"] + hyp_rows
    cut = [f for f in findings if f["disposition"] == "below_threshold"]
    for r in table + cut:
        if r.get("sites"):
            r["sites"] = [paths.site(s) for s in r["sites"]]
        if r.get("file"):
            r["file"] = paths.rel(str(r["file"]))
    require_three_fields(table, errors)
    if errors:
        fail(EXIT_CONTRACT, "; ".join(errors))

    head = git("rev-parse", "HEAD").stdout.strip()
    if head != run.run["head_sha"]:
        fail(EXIT_HEAD, f"HEAD сдвинулся во время прогона: было {run.run['head_sha']}, стало {head}")

    order = {s: i for i, s in enumerate(SEVERITIES)}
    table.sort(key=lambda r: (order.get(r["severity"], 9), str(r["id"])))
    for i, r in enumerate(table, 1):
        r["n"] = i
    not_problem = [f for f in findings if f["disposition"] == "not_a_problem"]
    counts = {"raw": len(findings)}
    for d in DISPOSITIONS:
        counts[d] = sum(1 for f in findings if f["disposition"] == d)
    if counts["raw"] != sum(counts[d] for d in DISPOSITIONS):
        fail(EXIT_CONTRACT, "счёт не сходится")

    sibling.sort(key=lambda r: (order.get(r["severity"], 9), str(r["id"])))
    old = run.pre_existing(paths)
    md = render_markdown(run, table, hyps, not_problem, counts, records, sibling, cut, old)
    report = Path(run.run["report_path"])
    report.write_text(md, encoding="utf-8")
    record = dict(run.run, hypotheses=hyps, findings=findings + hyp_rows, roles=list(records.values()), counts=counts)
    if "contract" in run.run:
        # Kept apart from `findings`: read_prev seeds the next round from those, and a sibling's fix is no seed here.
        record["sibling"] = sibling
    if old[0]:
        # Out of `findings` for the same reason: a defect this review does not own must not seed a fix hypothesis.
        record["pre_existing"] = old[0]
    report.with_suffix(".json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")

    sev = {s: sum(1 for r in table if r["severity"] == s) for s in SEVERITIES}
    lines = [f"{RECEIPT_PREFIX} {report} ({gitignore_note(report)})", f"Coverage: {coverage_line(run)}",
             " · ".join(f"{s} {sev[s]}" for s in SEVERITIES)]
    esc = escalation_text(run, records)
    if esc:
        lines.append(esc)
    wide = widened_line(run, hyps)
    if wide:
        lines.append(wide)
    cr = code_review_line(run, records, hyps)
    if cr:
        lines.append(cr)
    seam = contract_line(run, hyps, table, sibling)
    if seam:
        lines.append(seam)
    if old[0]:
        lines.append(f"{SEC_PRE_EXISTING}: {len(old[0])} — скептик не проверял, заводить ли долг, решает автор")
    if run.dec.get("inline_reader"):
        lines.append(f"Чтение: inline (reader: {run.dec['inline_reader']})")
    print("\n".join(lines))


# ---------------------------------------------------------------- envelope

ENVELOPE_STEM_RE = re.compile(r"^(?P<role>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)-(?P<n>[1-9]\d*)$")


HANDBACK_TOOL = "SubagentHandback"


def final_agent_text(path):
    """The agent's answer to the last message it got; a file with no transcript record is that answer itself.

    A handback outranks text of the same turn: agents go on to write "Report delivered." or a prose recap after it.
    """
    raw = Path(path).read_text(encoding="utf-8")
    last, handed_back, transcript = None, False, False
    for line in raw.splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        msg = rec.get("message") if isinstance(rec, dict) else None
        if not isinstance(msg, dict):
            continue
        transcript = True
        content = msg.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else [
            c for c in content or [] if isinstance(c, dict)]
        if msg.get("role") == "user":
            if not rec.get("isMeta") and not any(c.get("type") == "tool_result" for c in blocks):
                handed_back = False
            continue
        if msg.get("role") != "assistant":
            continue
        for c in blocks:
            if c.get("type") == "tool_use" and c.get("name") == HANDBACK_TOOL:
                answer = (c.get("input") or {}).get("message")
                if isinstance(answer, str) and answer.strip():
                    last, handed_back = answer, True
        text = "\n".join(c["text"] for c in blocks if c.get("type") == "text" and c.get("text"))
        if text.strip() and not handed_back:
            last = text
    return last if transcript else raw


def envelope_summary(env):
    counts = []
    for key in ("hypotheses", "candidates", "findings", "verdicts", "questions", "items", "uncovered", "pre_existing"):
        if isinstance(env.get(key), list):
            counts.append(f"{key} {len(env[key])}")
    sev = [c.get("severity") for c in (env.get("candidates") or env.get("findings") or []) if isinstance(c, dict)]
    if sev:
        counts.append("severity " + " ".join(f"{s}:{sev.count(s)}" for s in ("Critical", "High", "Medium", "Low") if sev.count(s)))
    words = [str(v.get("verdict")) for v in env.get("verdicts") or [] if isinstance(v, dict)]
    if words:
        counts.append("verdict " + " ".join(f"{w}:{words.count(w)}" for w in sorted(set(words))))
    if env.get("status"):
        counts.append(f"status {env['status']}")
    return ", ".join(counts) or "пустой конверт"


def cmd_envelope(a):
    m = ENVELOPE_STEM_RE.match(a.name)
    if not m:
        fail(EXIT_INPUT, f"имя конверта {a.name!r} не в форме <role>-<n>")
    role = m["role"]
    if role not in roles_data().get("roles", {}):
        fail(EXIT_INPUT, f"роль {role!r} не из roles.json")
    if role == "code-review":
        fail(EXIT_INPUT, "code-review-<n>.json собирает сессия из массива /code-review (report.md §Run directory)")
    target_dir = run_dir_for(a.report) / "envelopes"
    if not target_dir.is_dir():
        fail(EXIT_INPUT, f"нет {target_dir} — сначала init")
    try:
        text = final_agent_text(a.source)
    except FileNotFoundError:
        fail(EXIT_INPUT, f"транскрипт агента не найден: {a.source}")
    if text is None:
        fail(EXIT_INPUT, f"в транскрипте нет ответа агента: {a.source}")
    blocks = re.findall(r"```json\s*\n(.*?)```", text, flags=re.S)
    body = blocks[-1].strip() if blocks else text.strip()
    try:
        env = json.loads(body)
    except json.JSONDecodeError as e:
        fail(EXIT_INPUT, f"итоговый ответ агента не разбирается как JSON ({e}); верни конверт агенту")
    (target_dir / f"{a.name}.json").write_text(body + "\n", encoding="utf-8")
    # The session picks the skeptics' targets before render runs, so it learns here what the table will cut.
    mode = load_json(run_dir_for(a.report) / "run.json", "run.json").get("mode")
    cut = [str(f.get("id")) for f in env.get("findings") or [] if isinstance(f, dict)
           and under_bar(mode, norm_severity(f.get("severity")), f.get("confidence"))]
    print(f"{a.name}: {envelope_summary(env)}" + (f"; ниже порога confidence: {', '.join(cut)}" if cut else ""))


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(prog="review_run.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("--mode", required=True, choices=("quick", "deep", "final"))
    i.add_argument("--scope", required=True, choices=("uncommitted", "staged", "branch", "since"))
    i.add_argument("--report", required=True)
    i.add_argument("--base")
    i.add_argument("--ref")
    i.add_argument("--prev")
    i.add_argument("--paths-from")
    i.add_argument("--code-review-contract", action="store_true")
    i.add_argument("--hypothesis-contract", action="store_true")
    s = sub.add_parser("shard")
    s.add_argument("--role", required=True)
    s.add_argument("--files-from", required=True)
    for name in ("check", "render"):
        sub.add_parser(name).add_argument("--report", required=True)
    env_p = sub.add_parser("envelope")
    env_p.add_argument("--report", required=True)
    env_p.add_argument("--name", required=True)
    env_p.add_argument("--from", dest="source", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return EXIT_INPUT if e.code else 0
    try:
        {"init": cmd_init, "shard": cmd_shard, "check": cmd_check, "render": cmd_render,
         "envelope": cmd_envelope}[a.cmd](a)
    except RunError as e:
        prefix = f"{RENDER_REFUSED} " if a.cmd == "render" else ""
        where = f" (рабочий каталог: {run_dir_for(a.report).resolve()})" if a.cmd == "render" else ""
        print(f"{prefix}{e}{where}", file=sys.stderr)
        return e.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
